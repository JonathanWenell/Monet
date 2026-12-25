// Exercise the real process backend in the isolated Fedora build container.
#include <QCoreApplication>
#include <QEventLoop>
#include <QItemSelectionModel>
#include <QProcess>
#include <QTimer>
#include <malloc.h>

#include "extended_process_list.h"
#include "monet-subscriptions.h"
#include <processcore/process_attribute.h>
#include <processcore/process_data_model.h>

using namespace KSysGuard;

static QModelIndex findProcess(ProcessDataModel &model, Process *process, const QModelIndex &parent = {})
{
    for (int row = 0; row < model.rowCount(parent); ++row) {
        const auto index = model.index(row, 0, parent);
        if (index.internalPointer() == process)
            return index;
        if (model.hasChildren(index)) {
            const auto child = findProcess(model, process, index);
            if (child.isValid())
                return child;
        }
    }
    return {};
}

static size_t allocated()
{
    const auto stats = mallinfo2();
    return stats.uordblks + stats.hblkhd;
}

static void checkProviders(ExtendedProcesses *processes)
{
    // Both tables observe one provider. No real network or GPU is needed.
    ProcessDataProvider provider(processes, {});
    ProcessAttribute sample(QStringLiteral("test"), &provider);
    QObject first, second;
    MonetSubscriptions apps, rows;
    int a = 0, b = 0;
    // Providers listen for this signal. Omitting that listener can hide a
    // Qt connection lock re-entry when the last table disconnects.
    int transitions = 0;
    QObject::connect(&sample, &ProcessAttribute::enabledChanged, &provider, [&](bool) { ++transitions; });
    apps.watch(&sample, &first, [&](Process *) { ++a; });
    rows.watch(&sample, &second, [&](Process *) { ++b; });
    auto settle = [] {
        QEventLoop loop;
        QTimer::singleShot(1000, &loop, &QEventLoop::quit);
        loop.exec();
    };
    apps.setActive(false);
    rows.setActive(false);
    rows.setActive(true); // A quick page switch must cancel the pause.
    settle();
    sample.dataChanged(nullptr);
    if (!sample.enabled() || a || b != 1 || transitions != 1)
        qFatal("A hidden table kept sampling or interrupted a visible table");
    rows.setActive(false);
    settle();
    if (sample.enabled() || transitions != 2)
        qFatal("Last hidden table failed to release the provider");
    apps.setActive(true);
    apps.setActive(true);
    sample.dataChanged(nullptr);
    if (!sample.enabled() || a != 1 || b != 1 || transitions != 3)
        qFatal("Restoring a table lost or duplicated the provider subscription");
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    auto processes = ExtendedProcesses::instance();
    if (!app.arguments().contains("--tree"))
        checkProviders(processes.data());
    ProcessDataModel model;
    model.setEnabledAttributes({"pid", "name", "usage"});
    model.setFlatList(!app.arguments().contains("--tree"));
    model.setEnabled(false);
    ProcessAttribute *usage = nullptr;
    for (auto *attribute : processes->attributes()) {
        if (attribute->id() == "usage")
            usage = attribute;
    }
    QProcess child;
    child.start("/usr/bin/sleep", {"60"});
    if (!usage || !child.waitForStarted())
        qFatal("Missing process usage attribute or test child");
    const auto pid = child.processId();
    processes->updateAllProcesses();
    auto *me = processes->getProcess(app.applicationPid());
    auto *other = processes->getProcess(pid);
    const QPersistentModelIndex current(findProcess(model, me));
    const QPersistentModelIndex removed(findProcess(model, other));
    if (!current.isValid() || !removed.isValid())
        qFatal("Test processes missing from table");
    const QPersistentModelIndex parent(current.parent());
    QItemSelectionModel selection(&model);
    selection.setCurrentIndex(current, QItemSelectionModel::ClearAndSelect | QItemSelectionModel::Rows);

    // Keep the event loop stopped while another table updates these two
    // cells. One index per signal would allocate at least 8 MB on x86_64.
    const auto baseline = allocated();
    for (int i = 0; i < 1000000; ++i)
        usage->dataChanged(i % 5 ? me : other);
    if (allocated() > baseline + 2 * 1024 * 1024)
        qFatal("Duplicate cells accumulated while hidden");
    child.terminate();
    if (!child.waitForFinished())
        qFatal("Test child failed to exit");
    for (int i = 0; i < 3 && processes->getProcess(pid); ++i)
        processes->updateAllProcesses();

    bool notified = false;
    QObject::connect(&model, &QAbstractItemModel::dataChanged, [&](const QModelIndex &a, const QModelIndex &b) {
        if (a.isValid() && a.parent() == current.parent() && a.row() <= current.row() && b.row() >= current.row()
            && a.column() <= 2 && b.column() >= 2)
            notified = true;
    });
    model.setEnabled(true);
    auto *timer = model.findChild<QTimer *>();
    if (!timer || !QMetaObject::invokeMethod(timer, "timeout") || !notified || !current.isValid() || removed.isValid()
        || current.parent() != parent || !selection.isSelected(current) || selection.currentIndex().internalPointer() != me)
        qFatal("Process selection, parent, removal or refresh did not survive reactivation");
}

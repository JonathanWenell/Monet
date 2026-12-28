// Read a single Settings request with the same cascading rules as
// kreadconfig6 --file. Keep neither a daemon nor a cross-request cache.
#include <KConfig>
#include <KConfigGroup>
#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <cstdio>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    if (argc != 2)
        return 1;
    const auto requests = QJsonDocument::fromJson(argv[1]).array();
    if (requests.isEmpty() || requests.size() > 64)
        return 1;

    const KConfig power(QStringLiteral("powerdevilrc"), KConfig::NoGlobals);
    const KConfig locker(QStringLiteral("kscreenlockerrc"), KConfig::NoGlobals);
    QJsonArray values;
    for (const auto &request : requests) {
        const auto fields = request.toArray();
        if (fields.size() != 4 || !fields[2].isString() || !fields[3].isString())
            return 1;
        const auto file = fields[0].toString();
        if (file != QStringLiteral("powerdevilrc") && file != QStringLiteral("kscreenlockerrc"))
            return 1;
        const auto groups = fields[1].isString() ? QJsonArray{fields[1]} : fields[1].toArray();
        if (groups.isEmpty() || groups.size() > 2 || groups[0].toString().isEmpty())
            return 1;
        const KConfig &config = file == QStringLiteral("powerdevilrc") ? power : locker;
        KConfigGroup group = config.group(groups[0].toString());
        if (groups.size() == 2) {
            if (groups[1].toString().isEmpty())
                return 1;
            group = group.group(groups[1].toString());
        }
        values.append(group.readEntry(fields[2].toString(), fields[3].toString()));
    }
    const auto output = QJsonDocument(values).toJson(QJsonDocument::Compact);
    return std::fwrite(output.constData(), 1, output.size(), stdout) == size_t(output.size()) ? 0 : 1;
}

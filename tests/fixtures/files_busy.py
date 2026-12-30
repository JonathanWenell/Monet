"""One disposable Wayland editor and a real KIO Trash transaction, on private buses."""
import os
from pathlib import Path
import shutil
import subprocess
import sys


def edit(document, output):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox, QTextEdit

    app = QApplication([])
    app.setApplicationName('Sample Editor')

    class Editor(QTextEdit):
        def closeEvent(self, event):
            box = QMessageBox(QMessageBox.Question, 'Sample Editor', 'Save the unsaved changes?',
                              QMessageBox.Save | QMessageBox.Cancel, self)
            # Exercise the editor's actual Cancel and Save routes in that order.
            first = not (document.parent / '.cancelled').exists()

            def respond():
                assert box.grab().save(str(output / 'save-prompt.png'))
                box.button(QMessageBox.Cancel if first else QMessageBox.Save).click()

            QTimer.singleShot(800, respond)
            if box.exec() != QMessageBox.Save:
                event.ignore()
                (document.parent / '.cancelled').touch()
                return
            stream.seek(0)
            stream.write(self.toPlainText())
            stream.truncate()
            stream.flush()
            event.accept()

    with document.open('r+') as stream:
        editor = Editor()
        editor.setWindowTitle('Notes — Sample Editor')
        editor.setPlainText(stream.read() + ' and edits')
        editor.show()
        QTimer.singleShot(500, lambda: (document.parent / '.ready').touch())
        app.exec()


def check_running(home, data, find, window, output, wait):
    from tools.test import stop

    def key(*args):
        subprocess.run(['xdotool', *args], check=True, timeout=5)

    def capture(name):
        subprocess.run([sys.executable, '-c',
            'from PySide6.QtGui import QGuiApplication;import sys;a=QGuiApplication([]);'
            'assert a.primaryScreen().grabWindow(0).save(sys.argv[1])', str(output / name)], check=True)

    def click(name):
        button = wait(lambda: find(name, 'button', node_only=True))
        assert button.queryAction().doAction(0)

    def remove(shortcut='Delete'):
        key('windowfocus', '--sync', window)
        item = wait(lambda: find(document.name, 'list item'))
        # A second click on an already selected name starts inline rename.
        key('mousemove', str(item.x + 82), str(item.y + 180), 'click', '1',
            'mousemove', str(item.x + 82), str(item.y + item.height // 2), 'click', '1', 'key', shortcut)

    folder = home / 'Running'
    folder.mkdir()
    document = folder / 'Notes.txt'
    document.write_text('Draft')
    # KWin runs on the test bus only. Files and its dialogs stay on Xvfb.
    env = dict(os.environ, WAYLAND_DISPLAY='monet-busy-test', QT_QPA_PLATFORM='wayland',
               XDG_SESSION_TYPE='wayland', LIBGL_ALWAYS_SOFTWARE='1', LP_NUM_THREADS='2')
    env.pop('DISPLAY', None)
    compositor = home / 'kwin_wayland'
    editor = home / 'Sample Editor'
    for executable, target in ((shutil.which('kwin_wayland'), compositor), (sys.executable, editor)):
        shutil.copyfile(executable, target)
        target.chmod(0o700)

    with (output / 'editor.log').open('w') as log:
        children = []

        def start(args, *, stdin=None):
            child = subprocess.Popen(args, env=env, stdin=stdin, stdout=log, stderr=log, start_new_session=True)
            children.append(child)
            return child

        try:
            start([compositor, '--virtual', '--width', '1000', '--height', '680', '--no-lockscreen',
                   '--no-global-shortcuts', '--no-kactivities', '--socket', env['WAYLAND_DISPLAY']])
            wait(lambda: (Path(env['XDG_RUNTIME_DIR']) / env['WAYLAND_DISPLAY']).exists())
            app = start([editor, __file__, document, output])
            # Keep both unrelated processes alive until we close their pipes.
            # A fixed sleep could finish before the UI checks on a busy machine.
            neighbor = start(['cat'], stdin=subprocess.PIPE)
            wait(lambda: (folder / '.ready').exists())
            key('windowfocus', '--sync', window, 'key', 'ctrl+l')
            key('type', str(folder))
            key('key', 'Return')
            remove()
            wait(lambda: find('Close app', 'button'))
            wait(lambda: find('Sample Editor (PID ' + str(app.pid) + ')  ·  ' + str(document)
                              + '\n\nClose the app normally, or save your work and close the file yourself. Then retry.'))
            capture('in-use.png')
            click('Cancel')
            wait(lambda: not find('Close app', 'button'))
            assert app.poll() is None and not (folder / '.cancelled').exists()
            assert document.read_text() == 'Draft'
            remove()
            click('Close app')
            wait(lambda: (folder / '.cancelled').exists())
            assert app.poll() is None and document.read_text() == 'Draft'
            click('Retry')
            wait(lambda: find('Retry', 'button') and not find('Close app', 'button'))
            assert app.poll() is None and document.read_text() == 'Draft'
            capture('retry.png')
            click('Cancel')
            wait(lambda: not find('Retry', 'button'))
            remove()
            click('Close app')
            assert app.wait(timeout=10) == 0
            assert document.read_text() == 'Draft and edits'
            click('Retry')
            wait(lambda: find('Move to Trash', 'button'))
            capture('trash-confirmation.png')
            click('Cancel')
            wait(lambda: not find('Move to Trash', 'button'))
            assert document.read_text() == 'Draft and edits'
            remove()
            click('Move to Trash')
            trash = data / 'Trash/files' / document.name
            wait(lambda: not document.exists() and trash.exists())
            assert trash.read_text() == 'Draft and edits'
            key('windowfocus', '--sync', window, 'key', 'ctrl+z')
            wait(lambda: document.exists() and not trash.exists())
            assert document.read_text() == 'Draft and edits'
            assert neighbor.poll() is None
            wait(lambda: find(document.name, 'list item'))
            capture('undo.png')
            remove('shift+Delete')
            wait(lambda: find('Delete Permanently', 'button') and find('Cancel', 'button'))
            capture('delete-confirmation.png')
            click('Cancel')
            wait(lambda: not find('Cancel', 'button'))
            assert document.read_text() == 'Draft and edits'

            # A background program has no verifiable window. Files must
            # leave it alone and let the user close it before retrying.
            document = folder / 'Sample'
            shutil.copy(shutil.which('cat'), document)
            sample = start([document], stdin=subprocess.PIPE)
            remove()
            wait(lambda: find('Retry', 'button'))
            assert not find('Close app', 'button') and sample.poll() is None
            capture('background-owner.png')
            sample.stdin.close()
            assert sample.wait(timeout=5) == 0
            click('Retry')
            click('Move to Trash')
            wait(lambda: not document.exists() and (data / 'Trash/files/Sample').is_file())
            assert neighbor.poll() is None
            neighbor.stdin.close()
            assert neighbor.wait(timeout=5) == 0
        except Exception:
            capture('busy-failure.png')
            raise
        finally:
            for process in reversed(children):
                if process.stdin:
                    process.stdin.close()
                if process.poll() is None:
                    stop(process)


if __name__ == '__main__':
    edit(Path(sys.argv[1]), Path(sys.argv[2]))

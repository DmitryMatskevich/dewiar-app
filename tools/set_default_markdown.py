"""Make the installed ai_help the current Mac user's Markdown editor, on request."""
import plistlib
import sys
import time
from pathlib import Path


def main():
    from AppKit import NSWorkspace
    from Foundation import NSDate, NSRunLoop, NSURL
    from UniformTypeIdentifiers import UTType

    bundle = Path('/Applications/ai_help.app')
    workspace = NSWorkspace.sharedWorkspace()
    markdown = UTType.typeWithFilenameExtension_('md')
    if not markdown or markdown.identifier() != 'net.daringfireball.markdown':
        sys.exit('Не удалось определить тип Markdown. Другие типы файлов не изменены.')
    info = plistlib.loads((bundle / 'Contents/Info.plist').read_bytes())
    if info.get('CFBundleIdentifier') != 'pro.ai-help.macos' or not any(
        item.get('CFBundleTypeRole') == 'Editor' and markdown.identifier() in item.get('LSItemContentTypes', [])
        for item in info.get('CFBundleDocumentTypes', [])
    ):
        sys.exit('Установите сборку ai_help с поддержкой Markdown.')
    url = NSURL.fileURLWithPath_isDirectory_(str(bundle), True)
    if workspace.URLForApplicationToOpenContentType_(markdown) != url:
        result = []
        workspace.setDefaultApplicationAtURL_toOpenContentType_completionHandler_(url, markdown, lambda error: result.append(error))
        deadline = time.monotonic() + 120
        while not result and time.monotonic() < deadline:
            NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.1))
        if not result:
            sys.exit('macOS не подтвердила выбор приложения за две минуты.')
        if result[0] is not None:
            sys.exit(str(result[0]))
    # LaunchServices can briefly return the previous bundle during registration.
    deadline = time.monotonic() + 10
    types = [UTType.typeWithFilenameExtension_(ext) for ext in ('md', 'markdown')]
    while time.monotonic() < deadline:
        if all(workspace.URLForApplicationToOpenContentType_(kind) == url for kind in types):
            print('ai_help выбран для .md и .markdown.')
            return
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.25))
    sys.exit('macOS ещё не выбрала ai_help. Проверьте свойства файла в Finder.')


if __name__ == '__main__':
    main()

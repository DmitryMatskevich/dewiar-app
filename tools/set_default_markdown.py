"""Make the installed Dewiar the current Mac user's Markdown editor, on request."""
import plistlib
import sys
import time
from pathlib import Path


def main():
    from AppKit import NSWorkspace
    from Foundation import NSDate, NSRunLoop, NSURL
    from UniformTypeIdentifiers import UTType

    bundle = Path('/Applications/Dewiar.app')
    workspace = NSWorkspace.sharedWorkspace()
    markdown = UTType.typeWithFilenameExtension_('md')
    if not markdown or markdown.identifier() != 'net.daringfireball.markdown':
        sys.exit('Не удалось определить тип Markdown. Другие типы файлов не изменены.')
    info = plistlib.loads((bundle / 'Contents/Info.plist').read_bytes())
    if info.get('CFBundleIdentifier') != 'pro.dewiar.macos' or not any(
        item.get('CFBundleTypeRole') == 'Editor' and markdown.identifier() in item.get('LSItemContentTypes', [])
        for item in info.get('CFBundleDocumentTypes', [])
    ):
        sys.exit('Установите сборку Dewiar с поддержкой Markdown.')
    url = NSURL.fileURLWithPath_isDirectory_(str(bundle), True)
    if workspace.URLForApplicationToOpenContentType_(markdown) != url:
        result = []
        workspace.setDefaultApplicationAtURL_toOpenContentType_completionHandler_(url, markdown, result.append)
        deadline = time.monotonic() + 120
        while not result and time.monotonic() < deadline:
            NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.1))
        if not result:
            sys.exit('macOS не подтвердила выбор приложения за две минуты.')
        if result[0] is not None:
            sys.exit(str(result[0]))
    for suffix in ('md', 'markdown'):
        handler = workspace.URLForApplicationToOpenContentType_(UTType.typeWithFilenameExtension_(suffix))
        if handler != url:
            sys.exit(f'Для .{suffix} выбран другой редактор. Проверьте свойства файла в Finder.')
    print('Dewiar выбран для .md и .markdown.')


if __name__ == '__main__':
    main()

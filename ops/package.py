"""Generate the same static-only archive locally and on GitHub Actions."""
from pathlib import Path
import zipfile

root = Path('public')
for name in ('index.html', 'css/main.css', 'js/boot.js'):
    if not (root / name).is_file() or not (root / name).stat().st_size:
        raise ValueError('missing ' + name)

if 'example.com/index.html' in (root / 'index.html').read_text():
    raise ValueError('Configure the production URL in _config.yml')

manifest = Path('deploy.yml')
if not manifest.is_file() or manifest.is_symlink() or not 0 < manifest.stat().st_size <= 4096:
    raise ValueError('Expected a regular deploy.yml up to 4 KiB')
if (root / manifest).exists():
    raise ValueError('deploy.yml is reserved for deployment')

with zipfile.ZipFile('site.zip', 'w', compression=zipfile.ZIP_STORED) as archive:
    archive.write(manifest)
    for file in sorted(root.rglob('*')):
        if file.is_symlink():
            raise ValueError('symlink rejected')
        if file.is_file():
            name = file.relative_to(root)
            if any(p.startswith('.') for p in name.parts) or file.suffix.lower() in {'.key', '.pem', '.p12', '.env'}:
                raise ValueError('private file rejected')
            archive.write(file, name)
print('Static site and deploy.yml packaged')

from pathlib import Path
from hashlib import sha256
import json
import re
import subprocess
import sys

PRIVATE = {'.env', 'config.json', 'state.json', 'profiles.json', 'preferences.json',
           'draft.json', 'subtitle-nvenc.txt', 'editor.json', 'split-recovery.json',
           'queue_preview.json', 'background.json', 'watch-session.json',
           'insights_cache.json', 'sync_options.json', 'sync_report.json', 'tiktok-preview.json',
           'publication-review.sqlite3', 'publication-review.sqlite3-journal',
           'publication-review.sqlite3-wal', 'publication-review.sqlite3-shm',
           'season-fingerprints.sqlite3', 'season-fingerprints.sqlite3-journal',
           'season-fingerprints.sqlite3-wal', 'season-fingerprints.sqlite3-shm'}
SKIP = {'.git', '.venv', 'venv', '__pycache__', '.pytest_cache', 'build', 'dist',
        'release', 'verification', 'third_party'}
DOC_IMAGE_SHA256 = {
    # Built-in abstract animations only, pinned by path and content.
    'loops/00.mp4': 'ecc721c6a69e18c807cf5bf1d05a9d976ae88cfc1a468bc4e9702af7e98359eb',
    'loops/01.mp4': 'ea2982504a59e52370fd1da56a213b617688a873cc08be19ea3042528f8afb27',
    'loops/02.mp4': 'e2f956cc4bb6e16fcd57d0784ddd7e5c41dbbab72ab7c31e07c45f1db0abdfeb',
    'loops/03.mp4': '8c97306898705b4bdf78528b089db24a412d03568b283d81a073663549e74a82',
    'loops/04.mp4': '5d2c1762de615d4695380392b07e2184781ccd8b90050097b388ef68863976f7',
    'loops/05.mp4': '236013227bcd00dbe31b03ef4db1109110e0131646230d60a1e9a406841f9fc3',
    'loops/06.mp4': '11960c73de625c565fbfb1d8774528c5716ec78bd9d52dd37886ff619675e31e',
    'loops/07.mp4': '67c20e2a16d2e7f40002b0a486f6c0b1d4690877f53c40eb1aa991d099fb21d8',
    'loops/08.mp4': '1b321d3f2c25cd0fb2fbdfabb712726de681251f8c868e4b39d6f8a35e52e9e7',
    'loops/09.mp4': '5b39af56a346f8892def794aa5decb6183a5b3a790d2889a71871111f4a669d0',
    'loops/10.mp4': '25f3e0f21eb001c7cccf449f5cd4ef9d8aa7789f75d72d31dc4c16ab43cdc5ff',
    'loops/11.mp4': 'f64327ed216f4c93bf9ed852f3cde8f46ee91f11911448e42043c0f08cdeebfe',
    'loops/12.mp4': '8fec4e57dde2cf2f8f5624a4b4d6a2f5b3858375dff207a4af03b8169b0ce88a',
    'loops/13.mp4': '768296e6a9184968022dfe520752aa1ac85cb6db8076c0c76ee67d278d7c775e',
    'loops/14.mp4': 'ecc3d4923359d9326e5b888ef0e0d6d5c06de68fcaba01aa2cf771243c6e67f2',
    'launch_splash.png': '55778fec001860d3f2ccbd52bd50ad6e845c3dc3b546481faa4e99cb924180a1',
    'build_hooks/launch_motion.png': 'c3fdbc2dc47d925a357347ea72f779ebaf95cd2b50359f221a07cac1e1ccff81',
    'docs/buffer-images/01-open-settings.png': '186077eed19acf700e253e82cbd0891848fb1871aec2158dec7cc1855dc853c3',
    'docs/buffer-images/02-open-api.png': '20ed8dd09735bcfdab6099d9583be922dfae4a0028df067ed8373b1ffe7830bc',
    'docs/buffer-images/03-personal-access.png': 'f32b99f3b1e3307f8418f2e7bf781801672bfdfde9efc2e95a741b645a9bb5b7',
    'docs/buffer-images/generate-api-key.png': '54626017152351be7c4b5d02a668d36fb6045943088a7aefb84602130cfaf403',
    'docs/buffer-images/new-key.png': 'e0011dacacdd21162539b7eac7a0e1f6c1c58a283a463f2eb5ec131484271d79',
    'docs/r2-images/01-open-r2.png': '9b26035d740114a39e31dc04e4131af96b86926b035634fdc2b7896f52f9809d',
    'docs/r2-images/02-create-bucket.png': '513279665cf65a75f0c26da5cf00e404a5364af872b8f6d843932d7abb052917',
    'docs/r2-images/03-bucket-form.png': '7d34334354135b11b61dc6d4970d388bfdd275b85dbb64d210d34c7934ace9e3',
    'docs/r2-images/04-manage-tokens.png': '058fdc176f81c4ac81c99ffdda24e93c0a975d72d79bdb5b8548243ca3a3db4e',
    'docs/r2-images/05-user-token.png': '3410a5e39baaef19ca26cdd760b5ccdc0a70fe284d6d7385943b42dd00392fba',
    'docs/r2-images/06-bucket-permissions.png': '6d8421dda09da1e3574e78b1d29679a2fec6c0ca6a8129c325d578c587f6bbef',
    'docs/r2-images/07-s3-credentials.png': '73575a212f865026b71dcb980b6755bffba34453cd8db681c5f0bb13def6a263',
    'docs/r2-images/08-open-bucket.png': '618c3a5d7dd0a4635e460f7345bcf78123c008436027790b34875b6106d9e9b1',
    'docs/r2-images/09-bucket-settings.png': '8c719d348a45b9074a50ab50a088405dc877828b72baab885ea30e6bf0d0092c',
}
PATTERNS = [re.compile(rb'AKIA[0-9A-Z]{16}'),
            re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
            re.compile(rb'(?:ghp_|github_pat_)[A-Za-z0-9_]{30,}'),
            re.compile(rb'(?i)(?:BUFFER_API_KEY|R2_ACCESS_KEY_ID|R2_SECRET_ACCESS_KEY|ACRCLOUD_TOKEN)[\x22\x27]?\s*[=:]\s*[\x22\x27]?([A-Za-z0-9_./+-]{24,})')]

def inspect_bytes(label, data):
    findings = []
    path = Path(label.replace('\\', '/'))
    name = path.name.casefold()
    if (name in PRIVATE or name.endswith(('.env', '.gguf', '.srt', '.sqlite3', '.log'))
            or (name.startswith('.env.') and name != '.env.example')
            or set(part.casefold() for part in path.parts) & {'jetvideo data', 'subtitle-recovery', '.jetvideo-export-recovery'}):
        findings.append({'path': label, 'reason': 'private filename'})
    if path.suffix.lower() in ('.mp4', '.mov', '.webm', '.mkv', '.avi', '.m4v', '.wav', '.mp3', '.png', '.jpg', '.jpeg'):
        expected = DOC_IMAGE_SHA256.get(label.replace('\\', '/').removeprefix('git-history/'))
        if expected is None or sha256(data).hexdigest() != expected:
            findings.append({'path': label, 'reason': 'user media must not be in source'})
    for pattern in PATTERNS:
        if pattern.search(data):
            findings.append({'path': label, 'reason': 'possible credential/private key'})
            break
    return findings

def scan(root: Path):
    findings = []
    for path in root.rglob('*'):
        if not path.is_file() or set(path.relative_to(root).parts) & SKIP:
            continue
        findings += inspect_bytes(str(path.relative_to(root)), path.read_bytes())
    history = 'no Git repository'
    if (root/'.git').exists():
        history = 'all reachable and reflog Git blobs scanned'
        result = subprocess.run(['git','rev-list','--objects','--all','--reflog'], cwd=root, capture_output=True, check=True)
        seen = set()
        for row in result.stdout.decode('utf-8', 'replace').splitlines():
            oid, _, name = row.partition(' ')
            if oid in seen: continue
            seen.add(oid)
            kind = subprocess.run(['git','cat-file','-t',oid],cwd=root,capture_output=True,check=True).stdout.strip()
            if kind == b'blob':
                blob = subprocess.run(['git','cat-file','blob',oid],cwd=root,capture_output=True,check=True).stdout
                findings += inspect_bytes('git-history/' + name, blob)
    return {'ok': not findings, 'git_history': history, 'findings':findings}

if __name__ == '__main__':
    report = scan(Path(__file__).resolve().parent)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    sys.exit(0 if report['ok'] else 1)

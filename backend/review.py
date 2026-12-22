"""Aggregate confirmed annotations locally. Do not print audio, text or names."""
import json
import re
import unicodedata
from collections import Counter

from backend.review_store import review_root


def records(root):
    if not root.exists():
        return
    for folder in root.iterdir():
        if not re.fullmatch('[0-9a-f]{32}', folder.name):
            continue
        path = folder / 'review.jsonl'
        if folder.is_symlink() or folder.is_junction() or path.is_symlink():
            raise ValueError('Unexpected link')
        r = json.loads(path.read_text(encoding='utf8'))
        if (r['v'] != 1 or r['id'] != folder.name or r['audio'] != 'audio.npy'
                or not (folder / 'audio.npy').is_file() or r['sampleRate'] != 16000):
            raise ValueError('Invalid recording')
        yield r


def normalize(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text).casefold() if c.isalnum())


def distance(a, b):
    if a == b:
        return 0
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(previous[j] + 1, row[-1] + 1, previous[j-1] + (x != y)))
        previous = row
    return previous[-1]


def summarize(rows):
    stats = Counter()
    for row in rows:
        raw, final, spoken, edited = (normalize(row[k]) for k in ('raw', 'final', 'verbatim', 'edited'))
        if not spoken:
            raise ValueError('Empty reference')
        stats['samples'] += 1
        stats['characters'] += len(spoken)
        stats['raw_errors'] += distance(raw, spoken)
        stats['final_errors'] += distance(final, spoken)
        stats['misheard'] += raw != spoken
        stats['remaining'] += final != spoken
        stats['edited'] += spoken != edited
        stats['both'] += final != spoken and spoken != edited
        stats['edits'] += distance(spoken, edited)
        for word in ('呃', '嗯', '那个', '就是', '然后'):
            stats[word] += spoken.count(word) > edited.count(word)
        for target, n in Counter(normalize(t) for t in row['targets']).items():
            if not target:
                continue
            pattern = re.compile(r'(?<![a-z0-9])' + re.escape(target) + r'(?![a-z0-9])')
            if len(pattern.findall(spoken)) < n:
                stats['unscored'] += n
                continue
            stats['targets'] += n
            stats['miss'] += max(0, n - len(pattern.findall(raw)))
    return stats


def main():
    try:
        stats = summarize(records(review_root()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise SystemExit('无法读取完整的校对样本，请检查本地评测目录和标注。') from None
    n = stats['samples']
    if not n:
        print('还没有确认保存的样本。请先运行 npm run collect。')
        return
    print(f'已确认 {n} 条，逐字稿共 {stats["characters"]} 字。忽略标点、空格和大小写。')
    for title, key, errors in [('原始识别', 'misheard', 'raw_errors'), ('规则处理后', 'remaining', 'final_errors')]:
        print(f'{title}与逐字稿不同 {stats[key]}/{n} 条，CER {stats[errors]/stats["characters"]:.2%}')
    print(f'逐字稿到手改稿有改动 {stats["edited"]}/{n} 条，编辑距离合计 {stats["edits"]}。'
          f'其中 {stats["both"]} 条还需要纠正草稿识别结果。')
    print('手改后出现次数减少的样本数（可重叠）', '，'.join(f'{w} {stats[w]}' for w in ('呃', '嗯', '那个', '就是', '然后')))
    if stats['targets']:
        print(f'已标专名在原始识别中漏写或错写 {stats["miss"]}/{stats["targets"]} 次')
    if stats['unscored']:
        print(f'有 {stats["unscored"]} 个专名无法在逐字稿中独立匹配，不计入分母。')


if __name__ == '__main__':
    main()

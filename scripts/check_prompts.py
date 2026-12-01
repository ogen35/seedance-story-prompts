#!/usr/bin/env python3
"""检查 seedance-story-prompts 的输出里能用算术和字符串核对的条目。

用法：python3 check_prompts.py 输出.md

把完整输出（含【全组设定】、每段的「生成设置：」行和代码块）存成一个文件再运行。
只检查可以机械判定的条目：结构行与镜头数、时长是否一致，台词的时长预算（说话秒数按镜头合计：
每秒 5 个字，行间停顿各 1 秒，画内台词的镜头再加 1 秒），时间段是否连续，括号里有没有无效的重音或语速描述，
镜头描述的长度，质感句是否逐字一致。故事、构图和表演的质量仍按 SKILL.md 的审计清单人工核对。
有问题时退出码为 1。
"""
import math
import re
import sys

DUR_RE = re.compile(r'生成设置[：:]\s*(\d+)\s*秒')
SHOT_T_RE = re.compile(r'^镜头\s*(\d+)\s*[｜|]\s*(\d+)\s*[-–—~]\s*(\d+)\s*秒')
SHOT_RE = re.compile(r'^镜头\s*(\d+)\s*[：:｜|]')
LINE_RE = re.compile(r'^(.{1,24}?)台词（(.*?)）[：:]\s*\{(.*?)\}')
HEAD_RE = re.compile(r'^[#*\s]*片段\s*(\d+)\s*/\s*(\d+).*$', re.M)
# 质感句里不该出现的画面内容（启发式，命中后请人工确认）
SCENE_WORDS = ('路灯|街道|老街|雪|海|月光|窗|霓虹|便利店|屋顶|太空|夜色|夜晚|沙滩|办公室|'
               '烛|灯笼|雨|雾|皮肤|肤色|毛发')
PARAM_RE = re.compile(r'(?<!\d)(?:9:16|16:9|4:3|3:4|1:1|21:9|720p|1080p|2K|4K)(?!\d)', re.I)


def spoken_len(s):
    """要说出口的字数：汉字、字母和数字，标点不算。"""
    return len(re.findall(r'[一-鿿㐀-䶿A-Za-z0-9]', s))


def check(path):
    text = open(path, encoding='utf-8').read()
    heads = list(HEAD_RE.finditer(text))
    problems = 0
    looks = []
    total = 0
    has_dialogue = False
    if not heads:
        print('没有找到「片段 i/N」标题，无法检查。')
        return 1
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        chunk = text[h.start():end]
        name = f'片段 {h.group(1)}/{h.group(2)}'
        m = DUR_RE.search(chunk)
        dur = int(m.group(1)) if m else None
        code = re.search(r'```(?:text)?\n(.*?)```', chunk, flags=re.S)
        body = code.group(1) if code else ''
        issues = []
        if dur is None:
            issues.append('「生成设置：」行里没有时长')
        else:
            total += dur
            if not 4 <= dur <= 30:
                issues.append(f'时长 {dur} 秒不在 4–30 秒之间')
        if not body:
            issues.append('没有找到提示词代码块')
        g = re.search(r'【生成目标】\s*(.*?)(?=\n【|\Z)', body, flags=re.S)
        if g:
            lines_ = [l.strip() for l in g.group(1).strip().split('\n') if l.strip()]
            if len(lines_) > 1:
                look = lines_[-1]
            else:
                sents = [s for s in re.split(r'(?<=。)', lines_[0]) if s.strip()]
                look = ''.join(s for s in sents[1:] if '个镜头' not in s).strip()
            looks.append((name, look))
        if body and not re.search(r'^开始时', body, flags=re.M):
            issues.append('事件脚本没有「开始时」')
        if body and '结束时' not in body:
            issues.append('事件脚本没有「结束时」')
        for p in sorted(set(PARAM_RE.findall(body))):
            issues.append(f'提示词正文里有生成参数「{p}」')

        shots, order, rows, lengths, beats, slow = {}, [], {}, {}, {}, set()
        cur, inline, last_was_row, prose_before = None, False, False, ''
        for ln in body.split('\n'):
            s = ln.strip()
            mt, ms = SHOT_T_RE.match(s), SHOT_RE.match(s)
            if mt or ms:
                cur = int((mt or ms).group(1))
                if mt:
                    shots[cur] = (int(mt.group(2)), int(mt.group(3)))
                else:
                    shots.setdefault(cur, None)
                order.append(cur)
                lengths[cur] = len(s)
                last_was_row, prose_before = False, s
                if re.search(r'台词（[^）]*）[：:]\s*\{', s):
                    inline = True
                    issues.append(f'镜头{cur}：台词写在了镜头段落里，应另起一行')
                continue
            ml = LINE_RE.match(s) or re.match(r'^(.{1,24}?)台词()[：:]\s*\{(.*?)\}', s)
            if ml:
                if '一个字一个字' in prose_before:
                    slow.add(cur)
                rows.setdefault(cur, []).append((ml.group(1).strip(), ml.group(2), ml.group(3)))
                last_was_row = True
            elif s:
                if last_was_row and cur in rows and not s.startswith(('说完', '结束时')):
                    beats[cur] = beats.get(cur, 0) + 1      # 两行台词之间的停顿动作
                last_was_row, prose_before = False, s
        for k, n in lengths.items():
            if n > 200:
                issues.append(f'镜头{k}：描述 {n} 字，超过 200 字（普通镜头 40–120 字，记忆镜头不超过 180 字）')

        speech = 0
        for k in order:
            if k not in rows:
                continue
            has_dialogue = True
            rng = shots.get(k)
            speakers = set()
            chars = 0
            for spk, brk, line in rows[k]:
                chars += spoken_len(line)
                speakers.add(spk)
                where = f'镜头{k}「{line[:8]}…」'
                if re.search(r'重音|重读|语速', brk):
                    issues.append(f'{where}：括号里写重音或语速没有效果，改用断行、停顿和叙述句')
                if re.search(r'[「」“”"]', brk):
                    issues.append(f'{where}：括号里引用了台词的字，容易诱发字幕')
                if '上扬' in brk and not line.rstrip().endswith(('？', '?')):
                    issues.append(f'{where}：陈述句写了「上扬」，会被读成疑问')
                if re.search(r'一字一顿|咬牙切齿', brk):
                    issues.append(f'{where}：「一字一顿／咬牙切齿」会让每个字都重')
            sec = math.ceil(chars / (4 if k in slow else 5))
            # 行与行之间的停顿动作，每个按 1 秒计；最后一行之后的动作不算
            pause = max(0, min(beats.get(k, 0), len(rows[k]) - 1))
            offscreen = all('画外' in brk for _, brk, _ in rows[k])
            need = sec + pause + (0 if offscreen else 1)
            speech += sec
            if len(speakers) > 1:
                issues.append(f'镜头{k}：一个镜头里有 {len(speakers)} 个人说话')
            if rng is None:
                continue
            edge = (not offscreen) and (rng[0] == 0 or (dur is not None and rng[1] == dur))
            if edge:
                need += 1
            have = rng[1] - rng[0]
            if have < need:
                why = f'说话 {sec} 秒 + 停顿 {pause} 秒' + ('' if offscreen else ' + 1 秒') + ('，片段首尾的镜头再加 1 秒' if edge else '')
                issues.append(f'镜头{k}：给了 {have} 秒，台词需要 {need} 秒（{why}）')
        untimed = [k for k in order if not shots.get(k)]
        if untimed:
            issues.append('这些镜头没有整数秒时间段：' + '、'.join(f'镜头{k}' for k in untimed))
        ms_ = re.search(r'共\s*(\d+)\s*个镜头[、，,]\s*(?:总时长\s*)?(\d+)\s*秒', body)
        if body and not ms_:
            issues.append('【生成目标】里没有结构行（共 N 个镜头、T 秒，硬切，正常速度）')
        elif ms_:
            if int(ms_.group(1)) != len(set(order)):
                issues.append(f'结构行写 {ms_.group(1)} 个镜头，事件脚本里有 {len(set(order))} 个')
            if dur is not None and int(ms_.group(2)) != dur:
                issues.append(f'结构行写 {ms_.group(2)} 秒，生成设置是 {dur} 秒')
        timed = [(k,) + shots[k] for k in order if shots.get(k)]
        if timed:
            contiguous = timed[0][1] == 0 and all(
                timed[j][2] == timed[j + 1][1] for j in range(len(timed) - 1))
            if not contiguous:
                issues.append('时间段没有从 0 开始首尾相接：' + ' '.join(f'{a}-{b}' for _, a, b in timed))
            if dur is not None and timed[-1][2] != dur:
                issues.append(f'时间段结束于 {timed[-1][2]} 秒，片段时长是 {dur} 秒')
        if rows:
            if dur and speech > dur * 3 / 4 + 1e-9:
                issues.append(f'说话秒数合计 {speech} 秒，超过片段时长 {dur} 秒的四分之三')
            if '不显示字幕' not in body:
                issues.append('有对白但没有写「画面不显示字幕」')
        elif body and not inline and '没有任何人声' not in body:
            issues.append('没有对白的片段没有写「音频里没有任何人声和旁白」')

        status = '通过' if not issues else f'{len(issues)} 处问题'
        extra = f'，说话 {speech} 秒' if rows else ''
        print(f'{name}（{dur} 秒，{len(lengths)} 个镜头{extra}）：{status}')
        for it in issues:
            print('  -', it)
        problems += len(issues)

    distinct = sorted(set(l for _, l in looks if l))
    if len(distinct) > 1:
        problems += 1
        print('质感句在各段不一致：')
        for l in distinct:
            print('  -', l)
    for l in distinct:
        hit = sorted(set(re.findall(SCENE_WORDS, l)))
        if hit:
            problems += 1
            print(f'质感句里可能有画面内容（{"、".join(hit)}），请确认它放进别的场景不会多出东西：{l}')
    if has_dialogue and '台词表' not in text:
        problems += 1
        print('有台词但输出里没有【台词表】')
    print(f'共 {len(heads)} 段，总时长 {total} 秒；', '全部通过。' if not problems else f'共 {problems} 处问题。')
    return 1 if problems else 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(check(sys.argv[1]))

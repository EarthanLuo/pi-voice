"""Standalone Windows review window. Never imported by the Pi extension."""
import re
import sys
import threading
import tkinter as tk
from queue import Empty, Queue
from tkinter import messagebox, ttk

from backend import worker
from backend.review_store import Take, review_root, save_review

LIMIT = 40


class ReviewWorker(worker.Worker):
    def __init__(self, stream_factory, recognizer_factory):
        self.jobs = Queue()
        self.events = Queue()
        super().__init__(self.jobs, None, recognizer_factory, stream_factory, sys.exit)

    def _emit(self, event):
        self.events.put(event)

    def _result(self, result, samples):
        self.events.put(Take(samples, result['raw'], result['text']))

    def run(self):
        try:
            self.loop()
        finally:
            self.events.put(None)


class Collector:
    def __init__(self, root, directory, start, stream_factory=worker._default_stream,
                 recognizer_factory=worker.Recognizer):
        self.root = root
        self.directory = directory
        self.start = start
        self.factories = stream_factory, recognizer_factory
        self.engine = None
        self.take = None
        self.expiry = None
        self.saved = 0
        self.attempts = 0
        root.title('pi-voice · 口述校对')
        frame = ttk.Frame(root, padding=18)
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(0, weight=1)
        self.status = ttk.Label(frame, font=('Microsoft YaHei UI', 12, 'bold'))
        self.status.grid(row=0, sticky='w')
        self.count = ttk.Label(frame)
        self.count.grid(row=0, sticky='e')
        self.boxes = []
        for i, title in enumerate(('模型原文', '规则处理后的草稿',
                                   '① 实际说了什么？只改听错的字，保留停顿词和重复',
                                   '② 想留下什么？在上句基础上去掉不需要的口语，别另作润色')):
            ttk.Label(frame, text=title).grid(row=1+i*2, sticky='w', pady=(8, 2))
            box = tk.Text(frame, height=2, width=64, wrap='char', font=('Microsoft YaHei UI', 11),
                          relief='solid', borderwidth=1, padx=6, pady=4, undo=False, exportselection=False)
            box.grid(row=2+i*2, sticky='nsew')
            frame.rowconfigure(2+i*2, weight=1)
            self.boxes.append(box)
        self.raw, self.final, self.spoken, self.edited = self.boxes
        self.spoken.bind('<<Modified>>', self.sync_edits)
        ttk.Label(frame, text='专名（可选，按出现次数用逗号分隔；不会加入词表）').grid(row=9, sticky='w', pady=(8, 2))
        self.targets = ttk.Entry(frame, exportselection=False)
        self.targets.grid(row=10, sticky='ew')
        actions = ttk.Frame(frame)
        actions.grid(row=11, sticky='ew', pady=(14, 0))
        self.record = ttk.Button(actions, command=self.toggle)
        self.record.pack(side='left')
        self.save_button = ttk.Button(actions, text='确认保存这一条…', command=self.save)
        self.save_button.pack(side='right')
        self.skip = ttk.Button(actions, text='丢弃  Esc', command=self.discard)
        self.skip.pack(side='right', padx=12)
        root.bind('<F8>', lambda _: self.toggle())
        root.bind('<Escape>', lambda _: self.discard())
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.reset('按 F8 开始，看到「录音中」再说话')
        root.after(40, self.poll)

    def show(self, phase, text):
        self.phase = phase
        self.status.configure(text=text)
        self.count.configure(text=f'本次已保存 {self.saved}/{LIMIT}')
        recording = phase == 'recording'
        self.record.configure(text='停止  F8' if recording else '录音  F8',
                              state='normal' if recording or phase == 'idle' else 'disabled')
        self.skip.configure(state='normal' if phase in ('starting', 'recording', 'decoding', 'review') else 'disabled')
        self.save_button.configure(state='normal' if phase == 'review' else 'disabled')

    def reset(self, text):
        if self.expiry is not None:
            self.root.after_cancel(self.expiry)
            self.expiry = None
        self.take = None
        self.last_spoken = ''
        for box in self.boxes:
            box.configure(state='normal')
            box.delete('1.0', 'end')
            box.configure(state='disabled')
        self.targets.configure(state='normal')
        self.targets.delete(0, 'end')
        self.targets.configure(state='disabled')
        if self.saved >= LIMIT:
            self.show('done', '本次评测已完成，可以关闭窗口')
            if self.engine:
                self.engine.jobs.put(worker._EOF)
        else:
            self.show('idle', text)

    def toggle(self):
        if self.phase == 'idle':
            if self.engine is None:
                self.engine = ReviewWorker(*self.factories)
                threading.Thread(target=self.engine.run, daemon=True).start()
            self.attempts += 1
            self.show('starting', '正在打开麦克风…')
            self.engine.jobs.put(self.start._replace(id=self.attempts))
        elif self.phase == 'recording':
            self.show('decoding', '正在转写…')
            self.engine.jobs.put(worker.Stop(self.attempts))

    def poll(self):
        while self.engine:
            try:
                event = self.engine.events.get_nowait()
            except Empty:
                break
            if event is None:
                self.engine = None
                if self.phase != 'done':
                    self.reset('已取消' if self.phase == 'discarding' else '录音进程已停止，请重试')
            elif self.phase == 'discarding':
                continue
            elif isinstance(event, Take):
                self.review(event)
            elif event['type'] == 'error':
                self.reset('本次未保存')
                messagebox.showerror('听写失败', event['message'], parent=self.root)
            elif event['type'] == 'decoding':
                self.show('decoding', '正在转写…')
            elif event['type'] == 'recording':
                self.show('recording', '录音中 · 再按 F8 停止')
            elif event['type'] == 'level' and self.phase == 'recording':
                self.status.configure(text=f"录音中 {event['seconds']:.1f} 秒 · F8 停止")
        self.root.after(40, self.poll)

    def review(self, take):
        self.take = take
        self.last_spoken = take.final
        for box, value in zip(self.boxes, [take.raw, take.final, take.final, take.final]):
            box.configure(state='normal')
            box.insert('1.0', value)
            if box in (self.raw, self.final):
                box.configure(state='disabled')
        self.spoken.edit_modified(False)
        self.targets.configure(state='normal')
        self.spoken.focus_set()
        self.show('review', '请校对 · 10 分钟未确认将丢弃')
        self.expiry = self.root.after(600_000, self.discard)

    def sync_edits(self, _):
        if not self.spoken.edit_modified():
            return
        self.spoken.edit_modified(False)
        if self.phase != 'review':
            return
        spoken = self.spoken.get('1.0', 'end-1c')
        if self.edited.get('1.0', 'end-1c') == self.last_spoken:
            self.edited.replace('1.0', 'end-1c', spoken)
        self.last_spoken = spoken

    def discard(self):
        if self.phase == 'review':
            self.reset('已丢弃，未保存')
        elif self.phase in ('starting', 'recording', 'decoding'):
            self.show('discarding', '正在取消…')
            self.engine.jobs.put(worker._EOF)

    def save(self):
        if self.phase != 'review':
            return
        spoken = self.spoken.get('1.0', 'end-1c').strip()
        edited = self.edited.get('1.0', 'end-1c').strip()
        targets = [s.strip() for s in re.split('[，,]', self.targets.get()) if s.strip()]
        if not any(c.isalnum() for c in spoken) or not edited or any(t not in spoken for t in targets):
            messagebox.showwarning('请检查校对', '两段校对文字不能为空，专名须在①中出现。', parent=self.root)
            return
        take = self.take
        approved = messagebox.askyesno('仅保存这一条？',
            f'将录音、原文、草稿、两段校对文字和所填专名明文保存到：\n{self.directory}\n\n不上传，不写入词表。',
            default='no', parent=self.root)
        if not approved or self.take is not take:
            return
        try:
            save_review(self.directory, take, verbatim=spoken, edited=edited, targets=targets)
        except (OSError, ValueError):
            messagebox.showerror('保存失败', '请检查权限或空间。可能留下 .partial 目录，请核对后处理。', parent=self.root)
            return
        self.saved += 1
        self.reset('这一条已保存 · 按 F8 继续')

    def close(self):
        if self.engine:
            self.engine.jobs.put(worker._EOF)
        self.take = None
        self.last_spoken = ''
        self.root.destroy()


def main():
    start = worker.parse_command(sys.stdin.read())
    if not isinstance(start, worker.Start):
        sys.exit('无法加载语音配置，请从包目录运行 npm run collect。')
    directory = review_root()
    root = tk.Tk()
    root.withdraw()
    if not messagebox.askyesno('开启本次本地评测？',
            f'只在此窗口按 F8 才打开麦克风。每条单独确认，最多 {LIMIT} 条。\n'
            f'确认后，音频和校对文字以明文保存在：\n{directory}\n\n'
            '不读取会话，不发送，不自动删除。建议 7 天内复核并清理。关闭窗口结束本次评测。',
            default='no', parent=root):
        root.destroy()
        return
    Collector(root, directory, start)
    root.deiconify()
    root.mainloop()


if __name__ == '__main__':
    main()

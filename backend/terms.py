import re


PI = re.compile(
    r"(?P<prefix>给|为|在)派(?="
    r"(?:里(?:面)?|中)?(?:再|也|先)?(?:装|安装|开发|增加|添加|做|写|启用|加载)"
    r"[^，。！？；\n]{0,12}(?:插件|扩展)|"
    r"(?:里(?:面)?|中|的)(?:输入框|对话框|快捷键|扩展|插件))"
)
GITHUB = re.compile(r"(?P<prefix>推送到|提交到|克隆自|上传到)给特哈布(?=$|[，。！？；\s]|上|的)")


def correct_terms(text, hotwords):
    if 'Pi' in hotwords:
        text = PI.sub(r'\g<prefix> Pi ', text)
    if 'GitHub' in hotwords:
        text = GITHUB.sub(r'\g<prefix> GitHub', text)
    return text

import unittest

from backend.terms import correct_terms


class TermTests(unittest.TestCase):
    def test_context_and_vocabulary_are_both_required(self):
        text = '先不要给派安装一个扩展。'
        self.assertEqual(correct_terms(text, ['Pi']), '先不要给 Pi 安装一个扩展。')
        self.assertEqual(correct_terms(text, []), text)
        text = '把这个分支推送到给特哈布。'
        self.assertEqual(correct_terms(text, ['GitHub']), '把这个分支推送到 GitHub。')

    def test_spoken_function_keys(self):
        self.assertEqual(correct_terms('按F八开始录音。', []), '按F8开始录音。')
        self.assertEqual(correct_terms('先按 F 八，再按 f十一或F十二。', []),
                         '先按 F8，再按 F11或F12。')

    def test_function_keys_leave_other_numbers_and_identifiers_alone(self):
        text = '按F8八次，等八分钟。检查 PDF八、F十三、F八十和 F八号。'
        self.assertEqual(correct_terms(text, ['F8']), text)

    def test_unrelated_homophones_and_code_stay_intact(self):
        for text in ['给派出所安装一个插件。', '我喜欢吃苹果派。', '这个流派的插件有两个。',
                     '不要给派发消息。', 'Pi 3.14', '先不要提交代码。', '给派安装门锁。这里有插件。']:
            self.assertEqual(correct_terms(text, ['Pi', 'GitHub']), text)

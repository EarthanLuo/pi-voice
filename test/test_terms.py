import unittest

from backend.terms import Rule, apply_terms, correct_terms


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

    def test_builtin_corrections_report_term_and_function_changes(self):
        text, changes = apply_terms('把分支推送到给特哈布，按F八结束。', ['GitHub'])
        self.assertEqual(text, '把分支推送到 GitHub，按F8结束。')
        self.assertEqual(changes, [
            {'from': '给特哈布', 'to': 'GitHub', 'kind': 'term'},
            {'from': 'F八', 'to': 'F8', 'kind': 'function'},
        ])

    def test_no_changes_when_nothing_matches(self):
        text, changes = apply_terms('你好世界', ['Pi', 'GitHub'], [Rule('派', 'Pi')])
        self.assertEqual(text, '你好世界')
        self.assertEqual(changes, [])

    def test_direct_rule_replaces_every_literal_occurrence(self):
        text, changes = apply_terms('打开库德，再打开库德。', (), [Rule('库德', 'Cursor', ())])
        self.assertEqual(text, '打开Cursor，再打开Cursor。')
        self.assertEqual(changes, [
            {'from': '库德', 'to': 'Cursor', 'kind': 'direct'},
            {'from': '库德', 'to': 'Cursor', 'kind': 'direct'},
        ])

    def test_rules_match_literals_not_patterns(self):
        rules = [Rule('a.b', 'X', ()), Rule('.*', 'Y', ())]
        text, changes = apply_terms('a.b axb .*', (), rules)
        self.assertEqual(text, 'X axb Y')
        self.assertEqual([change['kind'] for change in changes], ['direct', 'direct'])

    def test_replacements_never_cascade_or_rematch_output(self):
        text, changes = apply_terms('甲', (), [Rule('甲', '乙', ()), Rule('乙', '丙', ())])
        self.assertEqual(text, '乙')
        self.assertEqual(changes, [{'from': '甲', 'to': '乙', 'kind': 'direct'}])

        rules = [Rule('甲', '乙', ()), Rule('乙', '丙', ())]
        text, changes = apply_terms('甲 乙', (), rules)
        self.assertEqual(text, '乙 丙')
        self.assertEqual([change['from'] for change in changes], ['甲', '乙'])

        text, _ = apply_terms('给派', (), [Rule('给派', 'F八', ())])
        self.assertEqual(text, 'F八')

    def test_changes_are_trimmed(self):
        text, changes = apply_terms('给 派 安装', (), [Rule(' 派 ', ' Pi ', ())])
        self.assertEqual(text, '给 Pi 安装')
        self.assertEqual(changes, [{'from': '派', 'to': 'Pi', 'kind': 'direct'}])

    def test_longer_source_wins_at_same_start(self):
        rules = [Rule('派', 'Y', ()), Rule('给派', 'X', ())]
        text, changes = apply_terms('给派安装', (), rules)
        self.assertEqual(text, 'X安装')
        self.assertEqual(changes, [{'from': '给派', 'to': 'X', 'kind': 'direct'}])

    def test_list_order_breaks_ties(self):
        rules = [Rule('派', '第一', ()), Rule('派', '第二', ())]
        self.assertEqual(apply_terms('派', (), rules), ('第一', [{'from': '派', 'to': '第一', 'kind': 'direct'}]))

    def test_conditional_rule_beats_unconditional_for_same_source(self):
        rules = [Rule('派', '直接', ()), Rule('派', '条件', ('安装',))]
        text, changes = apply_terms('给派安装扩展', (), rules)
        self.assertEqual(text, '给条件安装扩展')
        self.assertEqual(changes, [{'from': '派', 'to': '条件', 'kind': 'context'}])

        text, changes = apply_terms('给派发消息', (), rules)
        self.assertEqual(text, '给直接发消息')
        self.assertEqual(changes, [{'from': '派', 'to': '直接', 'kind': 'direct'}])

    def test_condition_must_appear_in_same_sentence(self):
        rules = [Rule('派', 'Pi', ('安装',))]
        text, changes = apply_terms(
            '给派发消息。给派安装扩展！给派装扩展？\n给派安装。', (), rules
        )
        self.assertEqual(text, '给派发消息。给Pi安装扩展！给派装扩展？\n给Pi安装。')
        self.assertEqual([change['kind'] for change in changes], ['context', 'context'])

    def test_condition_uses_english_sentence_breaks(self):
        rules = [Rule('派', 'Pi', ('安装',))]
        self.assertEqual(
            apply_terms('send 派 now; 给派安装扩展.', (), rules)[0],
            'send 派 now; 给Pi安装扩展.',
        )
        self.assertEqual(
            apply_terms('send 派 now. Then 给派安装扩展!', (), rules)[0],
            'send 派 now. Then 给Pi安装扩展!',
        )

    def test_decimal_point_does_not_split_sentence(self):
        rules = [Rule('派', 'Pi', ('3.14',))]
        self.assertEqual(apply_terms('版本 3.14 派安装', (), rules)[0], '版本 3.14 Pi安装')

    def test_custom_rule_beats_builtin_at_same_start(self):
        text, changes = apply_terms(
            '先不要给派安装一个扩展。', ['Pi'], [Rule('派', 'π', ())]
        )
        self.assertEqual(text, '先不要给π安装一个扩展。')
        self.assertEqual(changes, [{'from': '派', 'to': 'π', 'kind': 'direct'}])

    def test_overlapping_candidates_resolved_by_start_then_priority(self):
        rules = [Rule('AB', '1', ()), Rule('BC', '2', ())]
        text, changes = apply_terms('ABC', (), rules)
        self.assertEqual(text, '1C')
        self.assertEqual(changes, [{'from': 'AB', 'to': '1', 'kind': 'direct'}])

    def test_function_key_normalization_can_be_disabled(self):
        text, changes = apply_terms('按F八开始。', ['Pi'], (), False)
        self.assertEqual(text, '按F八开始。')
        self.assertEqual(changes, [])

        text, changes = apply_terms('给派安装一个扩展，按F八。', ['Pi'], (), False)
        self.assertEqual(text, '给 Pi 安装一个扩展，按F八。')
        self.assertEqual(changes, [{'from': '派', 'to': 'Pi', 'kind': 'term'}])

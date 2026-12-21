"""Pure tests: no network, database, secrets or external sends."""
import unittest
from app import microlab_manual as m

def example():
    return {'MICROLAB_INTERBANK_ACCOUNT':'000-0000000000',
            'MICROLAB_INTERBANK_CCI':'000-000-000000000000-00',
            'MICROLAB_BANK_BENEFICIARY':'CORIVA QA',
            'MICROLAB_YAPE_PLIN_PHONE':'900000000',
            'MICROLAB_YAPE_PLIN_BENEFICIARY':'QA',
            'MICROLAB_YAPE_PLIN_CONFIRMED':'true',
            'MICROLAB_MODE':'pilot','MICROLAB_PILOT_PHONE':'51900000000'}

class ManualPolicyTest(unittest.TestCase):
    def test_payment_methods(self):
        env=example()
        t=m.payment_text(env,'QA')
        for val in ['S/42','QR adjunto','Interbank','000-0000000000','000-000-000000000000-00','Yape o Plin','900000000','abono real']:
            self.assertIn(val,t)
        self.assertNotIn(m.SIGNUP,t)
        self.assertNotIn(m.LOGIN,t)
    def test_missing_or_invalid_config(self):
        for _,(key,_) in m.FIELDS.items():
            with self.subTest(key=key):
                env=example();env.pop(key)
                self.assertFalse(m.config_digest(env))
                with self.assertRaises(ValueError):m.payment_text(env,'QA')
        env=example();env['MICROLAB_YAPE_PLIN_PHONE']='123'
        self.assertFalse(m.config_digest(env))
        env=example();env['MICROLAB_YAPE_PLIN_CONFIRMED']='false'
        self.assertFalse(m.config_digest(env))
    def test_digest(self):
        env=example();a=m.config_digest(env);self.assertEqual(len(a),64)
        env['MICROLAB_MOODLE_TOKEN']='unused';self.assertEqual(m.config_digest(env),a)
        env['MICROLAB_BANK_BENEFICIARY']='OTHER';self.assertNotEqual(m.config_digest(env),a)
        env['MICROLAB_MODE']='live';self.assertNotEqual(m.config_digest(env),a)
        env['MICROLAB_MODE']='unexpected';self.assertFalse(m.config_digest(env))
    def test_signup_and_delivery(self):
        self.assertIn(m.SIGNUP,m.signup_text())
        self.assertIn(m.LOGIN,m.signup_text())
        self.assertIn('Todavía no tienes acceso confirmado',m.signup_text())
        self.assertIn('CUENTA LISTA',m.signup_text())
        self.assertIn('course/view.php?id=7',m.enrolled_text())
    def test_completion_checks(self):
        args=['22','ana@example.test','ana@example.test',7,True,True,True]
        self.assertTrue(m.completion_valid(*args))
        for index,val in [(0,'0'),(0,'1'),(0,'x'),(1,'other@example.test'),(3,8),(4,False),(5,False),(6,False)]:
            with self.subTest(index=index,val=val):
                bad=args.copy();bad[index]=val
                self.assertFalse(m.completion_valid(*bad))

if __name__=='__main__':unittest.main()

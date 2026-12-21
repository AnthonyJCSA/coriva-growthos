"""Pure contract tests: python -m unittest discover -s tests -p test_moodle55_contract.py."""
import unittest
from types import SimpleNamespace as S
from app import moodle55_contract as c
class TestContract(unittest.TestCase):
    def health(self,**changes):
        return dict(ready=True,courseid=7,shortname='ACL-MICROLAB-PRO',contract=c.CONTRACT,**changes)
    def test_health_good(self):self.assertTrue(c.health_ok(self.health()))
    def test_health_wrong_course(self):self.assertFalse(c.health_ok(dict(self.health(),courseid=8)))
    def test_health_wrong_shortname(self):self.assertFalse(c.health_ok(dict(self.health(),shortname='OTHER')))
    def test_health_wrong_contract(self):self.assertFalse(c.health_ok(dict(self.health(),contract='other')))
    def test_health_false(self):self.assertFalse(c.health_ok(dict(self.health(),ready=False)))
    def test_health_wrong_type(self):self.assertFalse(c.health_ok(dict(self.health(),courseid='7')))
    def test_enrollment(self):self.assertTrue(c.enrollment_ok(dict(enrolled=True,userid=20,courseid=7,contract=c.CONTRACT)))
    def test_wrong_course(self):self.assertFalse(c.enrollment_ok(dict(enrolled=True,userid=20,courseid=1,contract=c.CONTRACT)))
    def test_wrong_userid(self):self.assertFalse(c.enrollment_ok(dict(enrolled=True,userid=True,courseid=7,contract=c.CONTRACT)))
    def test_missing_contract(self):self.assertFalse(c.enrollment_ok(dict(enrolled=True,userid=20,courseid=7)))
    def test_exact_price(self):
        for n in ('42','42.00',42):self.assertTrue(c.exact_price(n))
        for n in ('214','41.99','NaN','Infinity','USD 42',None):self.assertFalse(c.exact_price(n))
    def test_approval(self):
        o=S(status='approved',decided_at=1,bank_reference='TEST001',amount='42')
        d=S(decision='approve',bank_amount='42',operator_id='operator')
        self.assertTrue(c.bank_verified(o,d))
        for change in [dict(status='pending_verification'),dict(bank_reference=None),dict(amount='214'),dict(decided_at=None)]:
            self.assertFalse(c.bank_verified(S(**(vars(o)|change)),d))
        for change in [dict(decision='reject'),dict(bank_amount=None),dict(bank_amount='41'),dict(operator_id=None)]:
            self.assertFalse(c.bank_verified(o,S(**(vars(d)|change))))
        self.assertFalse(c.bank_verified(o,None))
    def test_pilot(self):
        e={'MICROLAB_MODE':'pilot','MICROLAB_PILOT_PHONE':'51999000111'}
        self.assertTrue(c.chat_allowed('51999000111@c.us',e))
        self.assertTrue(c.chat_allowed('51999000111@s.whatsapp.net',e))
        self.assertFalse(c.chat_allowed('519990001112@c.us',e))
        self.assertFalse(c.chat_allowed('51999000111@lid',e))
        self.assertFalse(c.chat_allowed('51999000111@c.us',{}))
        self.assertFalse(c.chat_allowed('51999000111@c.us',{'MICROLAB_MODE':'typo'}))
        self.assertTrue(c.chat_allowed('51999000111@c.us',{'MICROLAB_MODE':'live'}))
if __name__=='__main__':unittest.main()

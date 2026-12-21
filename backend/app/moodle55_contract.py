"""Fail-closed MicroLab protocol, isolated from ORM or web framework."""
import re
from decimal import Decimal, InvalidOperation
from typing import Mapping
COURSE_ID=7
SHORTNAME='ACL-MICROLAB-PRO'
CONTRACT='microlab-course7-v1'
PRICE=Decimal('42.00')
def health_ok(result):
    return isinstance(result,dict) and result.get('ready') is True and type(result.get('courseid')) is int and result['courseid']==COURSE_ID and result.get('shortname')==SHORTNAME and result.get('contract')==CONTRACT
def enrollment_ok(result):
    return isinstance(result,dict) and result.get('enrolled') is True and type(result.get('userid')) is int and result['userid']>1 and type(result.get('courseid')) is int and result['courseid']==COURSE_ID and result.get('contract')==CONTRACT
def exact_price(amount):
    try:
        d=Decimal(str(amount))
        return d.is_finite() and d==PRICE
    except (InvalidOperation,ValueError,TypeError):return False
def bank_verified(order,decision):
    return bool(order and decision and order.status=='approved' and order.decided_at
        and isinstance(order.bank_reference,str) and re.fullmatch(r'[A-Z0-9]{4,120}',order.bank_reference)
        and exact_price(order.amount) and decision.decision=='approve'
        and exact_price(decision.bank_amount) and decision.operator_id)
def chat_allowed(address,env:Mapping[str,str]):
    mode=env.get('MICROLAB_MODE','pilot').strip().lower()
    if mode=='live':return True
    phone=env.get('MICROLAB_PILOT_PHONE','').strip()
    return bool(mode=='pilot' and re.fullmatch(r'[1-9][0-9]{7,14}',phone)
        and address in (phone,phone+'@c.us',phone+'@s.whatsapp.net'))

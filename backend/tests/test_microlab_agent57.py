"""Offline regression cases, no actual contacts, bank or Moodle requests."""
import unittest
from datetime import date,timedelta
import json
from app import microlab_agent57 as p

class AgentPolicy(unittest.TestCase):
    def test_personal_messages_even_with_known_paid_order(self):
        for t in ['La niña quiere pedir comida','Ok','Voy a pedir de una vez entonces','Una alita ok','Ya está durmiendo','gracias','ya','todo bien']:
            self.assertEqual(p.intent(t,known=True,recent=True),'silent',t)
            self.assertFalse(p.explicit_status(t))
    def test_no_context_greeting(self):
        self.assertEqual(p.intent('Hola'),'silent')
        self.assertEqual(p.intent('Hola',business_line=True),'greeting')
        self.assertEqual(p.intent('Hola, información sobre MicroLab'),'information')
        self.assertEqual(p.intent('Ya pagué',known=True),'silent')
        self.assertEqual(p.intent('Ya pagué MicroLab',known=True),'reported')
    def test_typed_intents(self):
        for t,k in [('MI ACCESO','status'),('¿Ya verificaron mi pago?','status'),('Olvidé mi contraseña','password'),('Cómo ingreso al curso','login'),('No aparece el curso','support'),('CUENTA LISTA','registration'),('HABLAR CON ASESOR','human'),('CONFIRMO ACCESO 42','transaction'),('¿Hay promociones de MicroLab?','promotion'),('ACEPTO NOVEDADES MICROLAB','marketing_yes'),('NO QUIERO NOVEDADES MICROLAB','marketing_no')]:
            self.assertEqual(p.intent(t,known=True,recent=True),k,t)
        self.assertIn('/login/forgot_password.php',p.RESET)
    def test_repeat(self):
        self.assertTrue(p.repeat_block('Pago pendiente','pago pendiente',timedelta(seconds=10)))
        self.assertFalse(p.repeat_block('Pago pendiente','pago pendiente',timedelta(minutes=16)))
        self.assertFalse(p.repeat_block('Pago pendiente','Pago aprobado',timedelta(seconds=10)))
        self.assertFalse(p.repeat_block('Pago pendiente','pago pendiente',timedelta(seconds=10),explicit_resend=True))
    def test_promo_dates_price_and_source_format(self):
        offer={'type':'microlab_promotion_v1','title':'Material adicional','benefit':'Guía de práctica','terms':'Para nuevos alumnos','price_pen':42,'starts_on':'2026-12-20','ends_on':'2026-12-25'}
        today=date(2026,12,21)
        self.assertIn('S/42',p.approved_promotion(json.dumps(offer),today))
        for changed in [{'price_pen':21},{'ends_on':'2026-12-20'},{'starts_on':'2026-12-22'},{'type':'unstructured'},{'benefit':'Paga en https://otro.example'}]:
            self.assertIsNone(p.approved_promotion(json.dumps({**offer,**changed}),today))
    def test_faq(self):
        faq={'type':'microlab_faq_v1','questions':['¿Qué materiales hay?'],'answer':'Guías de aprendizaje y ejercicios prácticos.'}
        self.assertEqual(p.approved_faq(json.dumps(faq),'Que materiales hay'),'Guías de aprendizaje y ejercicios prácticos.')
        self.assertIsNone(p.approved_faq(json.dumps(faq),'Otra pregunta'))
        self.assertIsNone(p.approved_faq(json.dumps({**faq,'answer':'Pago aprobado'}),'Que materiales hay'))
    def test_followup_opt_in_and_stage(self):
        age=timedelta(days=2)
        self.assertIsNone(p.followup('interested',age,False))
        self.assertIsNone(p.followup('interested',age,True,opted_out=True))
        self.assertIsNone(p.followup('interested',age,True,human=True))
        self.assertIsNone(p.followup('enrolled',age,True))
        self.assertIsNone(p.followup('interested',timedelta(days=31),True))
        self.assertEqual(p.followup('interested',age,True)['kind'],'marketing')
        self.assertEqual(p.followup('awaiting_registration',age,False)['kind'],'transactional')
        self.assertEqual(p.followup('pending_verification',age,False)['kind'],'operator')
        self.assertIn('No necesitas pagar de nuevo',p.followup('awaiting_payment',age,True)['text'])

if __name__=='__main__':unittest.main()

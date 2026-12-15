"""Local operator provisioning; never expose tokens to the model or repository."""
import argparse
from sqlalchemy import select
from .db import SessionLocal
from .project_models import GrowthProject
from .commerce50 import Operator,new_operator
from . import payments41

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['list','create','revoke']);p.add_argument('--project');p.add_argument('--name');p.add_argument('--role',choices=['finance','delivery','supervisor'],default='supervisor');p.add_argument('--id');a=p.parse_args()
    with SessionLocal() as db:
        if a.action=='list':
            for g in db.scalars(select(GrowthProject)):print(g.id,g.name)
            for o in db.scalars(select(Operator)):print(o.id,o.project_id,o.name,o.role,'active' if o.active else 'revoked')
        elif a.action=='create':
            if not a.project or not a.name:p.error('--project and --name required')
            o,token=new_operator(db,a.project,a.name,a.role);db.commit();print('ID:',o.id);print('TOKEN (visible once; store privately):',token)
        else:
            o=db.get(Operator,a.id) if a.id else None
            if not o:p.error('Unknown operator ID')
            o.active=False;db.commit();print('Revoked:',o.id)
if __name__=='__main__':main()

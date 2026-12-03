"""Importa o monitor de src/ e aponta todo o estado e config para uma pasta temporária:
os testes nunca mexem no ~/.local/state nem no ~/.config de quem roda."""
import atexit
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
import monitor as m  # noqa: E402

PASTA = tempfile.mkdtemp(prefix='sense8-teste-')
atexit.register(shutil.rmtree, PASTA, ignore_errors=True)
for nome in ('LOG', 'ESTADO', 'CONFIG', 'HIST', 'HOJE', 'AGORA', 'SEMANA', 'ESTADO_DISTRACOES', 'ESTADO_TRAVADOS'):
    setattr(m, nome, os.path.join(PASTA, nome.lower() + '.json'))

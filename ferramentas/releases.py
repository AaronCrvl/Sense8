#!/usr/bin/env python3
"""Cria no GitHub a release de cada versão do CHANGELOG.md que ainda não tem uma.
uso: ferramentas/releases.py [--listar]   --listar só mostra o que seria criado, sem falar com o GitHub."""
import os, re, subprocess, sys

REPO = os.environ.get('GITHUB_REPOSITORY', 'AaronCrvl/Sense8')


def versoes(texto):
    """[(versão, notas)] na ordem do arquivo: a mais nova primeiro."""
    achadas = re.findall(r'^## \[(\d+\.\d+\.\d+)\]\n(.*?)(?=^## |\Z)', texto, re.S | re.M)
    return [(v, notas.strip()) for v, notas in achadas]


def links_completos(notas, repo, tag):
    """Na página da release os links relativos quebram: apontam para o arquivo naquela versão."""
    return re.sub(r'\]\((?!https?:|#)([^)]+)\)', rf'](https://github.com/{repo}/blob/{tag}/\1)', notas)


def git(*args):
    return subprocess.run(['git', *args], capture_output=True, text=True, check=True).stdout.split()


def main(listar):
    with open('CHANGELOG.md', encoding='utf-8') as f:
        todas = versoes(f.read())
    for i, (versao, notas) in reversed(list(enumerate(todas))):   # da mais antiga para a mais nova
        tag = f'v{versao}'
        # a versão atual é o que está no ar agora; as antigas, o commit que as anunciou
        commit = git('rev-parse', 'HEAD')[0] if i == 0 else git('log', '--reverse', '--format=%H', f'-S## [{versao}]', '--', 'CHANGELOG.md')[0]
        if listar:
            print(tag, commit[:7])
        elif subprocess.run(['gh', 'release', 'view', tag], capture_output=True).returncode:
            subprocess.run(['gh', 'release', 'create', tag, '--target', commit, '--title', tag,
                            '--notes', links_completos(notas, REPO, tag), f'--latest={str(i == 0).lower()}'], check=True)


if __name__ == '__main__':
    main('--listar' in sys.argv)

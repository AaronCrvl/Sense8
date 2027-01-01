import importlib.util
import os
import unittest

_caminho = os.path.join(os.path.dirname(__file__), '..', 'ferramentas', 'releases.py')
_spec = importlib.util.spec_from_file_location('releases', _caminho)
releases = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(releases)


class TestReleases(unittest.TestCase):
    def test_versoes_do_changelog(self):
        texto = '# Changelog\n\n## [1.1.0]\n\n- novo\n\n## [1.0.0]\n\n- primeira\n\n## Dia 1\n\n- base\n'
        self.assertEqual(releases.versoes(texto), [('1.1.0', '- novo'), ('1.0.0', '- primeira')])

    def test_links_relativos_apontam_para_a_versao(self):
        saida = releases.links_completos('[a](docs/a.md) [b](https://b.dev)', 'eu/app', 'v1.0.0')
        self.assertEqual(saida, '[a](https://github.com/eu/app/blob/v1.0.0/docs/a.md) [b](https://b.dev)')

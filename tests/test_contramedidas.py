import time
import unittest

from tests.apoio import m

P = m.Proc


class TestFreio(unittest.TestCase):
    def test_acelera_fervendo_e_solta_de_uma_vez_gelado(self):
        f = m.Freio()
        f.ajustar(84, 72)
        self.assertIsNone(f.passo(85, 0))
        self.assertEqual(f.passo(85, 5), 'subiu')      # ≥ pausa: 5 s bastam
        self.assertIsNone(f.passo(81, 6))
        self.assertEqual(f.passo(81, 16), 'subiu')     # entre sobe e pausa: 10 s
        f.nivel = 3
        self.assertIsNone(f.passo(67, 20))
        self.assertEqual(f.passo(67, 30), 'soltou')
        self.assertEqual(f.nivel, 0)


class TestContramedidas(unittest.TestCase):
    def setUp(self):
        self.c = m.Contramedidas(sinal=lambda pid, s: None, confere=lambda *a: True, segundos=0)
        self.estavel = P(10, 1, 'build', 'R', 1, 60.0, 0, m.UID, 'make')

    def test_pico_de_um_ciclo_nao_vira_alvo(self):
        c, pico = self.c, P(11, 1, 'chrome', 'R', 1, 5.0, 0, m.UID, 'chrome')
        c.suavizar({10: self.estavel, 11: pico})
        c.suavizar({10: self.estavel, 11: pico})
        ev = c.passo(90, {10: self.estavel, 11: pico._replace(cpu=95.0)}, 0, eu=0)
        self.assertEqual(ev, [('pausou', 10, 'build')])
        self.assertEqual(c.motivo[10], 'calor')
        self.assertLessEqual(c.desde[10], time.time())

    def test_retomada_um_por_vez(self):
        c = self.c
        c.pausar(self.estavel)
        c.pausar(P(12, 1, 'node', 'R', 1, 50.0, 0, m.UID, 'node'))
        procs = {10: self.estavel._replace(estado='T'), 12: P(12, 1, 'node', 'T', 1, 0, 0, m.UID, 'node')}
        self.assertEqual(c.passo(70, procs, 100, eu=0), [('retomou', 10, 'build')])
        self.assertEqual(c.passo(70, procs, 100, eu=0), [('retomou', 12, 'node')])

    def test_vaivem_so_retoma_3_graus_mais_frio(self):
        c = self.c
        c.pausar(self.estavel)
        procs = {10: self.estavel._replace(estado='T')}
        self.assertEqual(c.passo(70, procs, 100, eu=0), [('retomou', 10, 'build')])
        c.pausar(self.estavel)   # pausado de novo logo depois de voltar
        self.assertEqual(c.vaivem['build'], 1)
        self.assertEqual(c.limite_retomar('build'), 69)
        self.assertEqual(c.passo(71, procs, 200, eu=0), [])
        self.assertEqual(c.passo(69, procs, 300, eu=0), [('retomou', 10, 'build')])


class TestAlvo(unittest.TestCase):
    def test_janela_em_foco_protege_o_app_mas_nao_o_shell_dentro_dele(self):
        procs = {20: P(20, 1, 'code', 'S', 1, 1, 0, m.UID, 'code'),
                 21: P(21, 20, 'code', 'R', 1, 80, 0, m.UID, 'code --type=renderer'),
                 22: P(22, 20, 'bash', 'S', 1, 0, 0, m.UID, 'bash'),
                 23: P(23, 22, 'cc1', 'R', 1, 90, 0, m.UID, 'cc1 x.c')}
        self.assertEqual(m.escolher_alvo(procs, eu=0, foco=20).pid, 23)
        procs[23] = procs[23]._replace(cpu=1)
        self.assertIsNone(m.escolher_alvo(procs, eu=0, foco=20))
        self.assertEqual(m.escolher_alvo(procs, eu=0).pid, 21)

    def test_jogo_do_wine(self):
        procs = {30: P(30, 1, 'explorer.exe', 'S', 1, 2, 0, m.UID, 'C:\\windows\\explorer.exe'),
                 31: P(31, 1, 'Hollow.exe', 'R', 1, 70, 0, m.UID, 'Z:\\games\\Hollow.exe')}
        self.assertEqual(m.detectar_jogo(procs, eu=0), (31, True))

    def test_servicos_da_sessao_nunca_sao_alvo(self):
        nomes = ['gjs', 'dconf-service', 'goa-daemon', 'gcr-ssh-agent', 'obexd', 'ssh-agent', 'p11-kit-server']
        procs = {40 + i: P(40 + i, 1, n, 'R', 1, 95, 0, m.UID, f'/usr/libexec/{n}') for i, n in enumerate(nomes)}
        procs[60] = P(60, 1, 'brave', 'R', 1, 50, 0, m.UID, '/opt/brave.com/brave/brave')
        self.assertEqual(m.escolher_alvo(procs, eu=0).pid, 60)
        del procs[60]
        self.assertIsNone(m.escolher_alvo(procs, eu=0))


class TestLeitura(unittest.TestCase):
    def test_leitor_de_procs(self):
        l = m.LeitorProcs()
        a, b = l.ler(), l.ler()
        self.assertTrue(a and l.donos)
        self.assertLess(abs(len(a) - len(b)), 20)

    def test_psi_em_porcentagem(self):
        self.assertTrue(0 <= m.pressao_memoria() <= 100)


if __name__ == '__main__':
    unittest.main()

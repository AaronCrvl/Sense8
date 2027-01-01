import os
import json
import time
import types
import unittest

from tests.apoio import m, PASTA

P = m.Proc


def bat(carga, status='Discharging'):
    return {'carga': carga, 'status': status, 'restante': 3600}


class TestDiario(unittest.TestCase):
    def setUp(self):
        self.sem, self.hoje = os.path.join(PASTA, 'semana-teste.json'), os.path.join(PASTA, 'hoje-teste.json')
        for f in (self.sem, self.hoje):
            if os.path.exists(f):
                os.remove(f)

    def dia_salvo(self):
        with open(self.hoje, 'w') as f:
            json.dump({'data': '2020-01-02', 'pico': 88, 'hora_pico': '14:00', 'soma': 6000, 'n': 100, 'acima80': 60,
                       'acima_pausa': 9, 'pausas': 2}, f)

    def test_dia_antigo_vai_para_a_semana_ao_abrir(self):
        self.dia_salvo()
        di = m.Diario(self.hoje, self.sem)
        self.assertEqual(di.arquivados, 1)
        self.assertEqual(di.dados['data'], time.strftime('%Y-%m-%d'))
        self.assertEqual(m.ler_semana(self.sem), [{'data': '2020-01-02', 'pico': 88, 'media': 60, 'acima80': 60, 'pausas': 2}])

    def test_virada_do_dia_com_o_app_aberto(self):
        self.dia_salvo()
        di = m.Diario(self.hoje, self.sem)
        di.amostra(70, 84)
        di.dados['data'] = '2020-01-01'
        di.amostra(71, 84)
        self.assertEqual([x['data'] for x in m.ler_semana(self.sem)], ['2020-01-01', '2020-01-02'])
        self.assertEqual(di.dados['n'], 1)

    def test_so_7_dias_e_dia_vazio_nao_entra(self):
        m.arquivar_dia({'data': '2020-01-02', 'pico': 88, 'soma': 60, 'n': 1, 'acima80': 0, 'pausas': 0}, self.sem)
        for i in range(10):
            m.arquivar_dia({'data': f'2019-12-{10 + i}', 'pico': 70, 'soma': 70, 'n': 1, 'acima80': 0, 'pausas': 0}, self.sem)
        m.arquivar_dia({'data': '2020-01-03', 'pico': None, 'soma': 0, 'n': 0}, self.sem)
        semana = m.ler_semana(self.sem)
        self.assertEqual(len(semana), 7)
        self.assertEqual(semana[-1]['data'], '2020-01-02')


class TestNuncaPausar(unittest.TestCase):
    def test_nunca_pausar(self):
        procs = {10: P(10, 1, 'chrome', 'R', 1, 50.0, 0, m.UID, '/opt/chrome'),
                 11: P(11, 1, 'node', 'R', 1, 40.0, 0, m.UID, 'node x')}
        self.assertEqual(m.escolher_alvo(procs, eu=0).nome, 'chrome')
        self.assertEqual(m.escolher_alvo(procs, eu=0, nunca={'chrome'}).nome, 'node')
        c = m.Contramedidas(sinal=lambda *a: None, confere=lambda *a: True, segundos=0)
        c.nunca = frozenset({'chrome'})
        ev = c.passo(90, procs, 0, eu=0) + c.passo(90, procs, 1, eu=0)
        self.assertEqual(ev[0][2], 'node', ev)


class TestAvisosBateria(unittest.TestCase):
    def setUp(self):
        self.avisos = []
        self.j = types.SimpleNamespace(config={'aviso_bateria': True}, bat_avisos=set(), bat_antes=None,
                                       notificar=lambda *a, **k: self.avisos.append((a[1], k.get('urgente'))))

    def test_descarregando_avisa_em_20_e_10(self):
        for carga in (25, 19, 18, 9, 8):
            m.Janela.vigiar_bateria(self.j, bat(carga))
        self.assertEqual(self.avisos, [('Bateria em 19%', False), ('Bateria em 9%', True)])

    def test_abriu_ja_abaixo_de_10_so_o_de_10(self):
        m.Janela.vigiar_bateria(self.j, bat(7))
        m.Janela.vigiar_bateria(self.j, bat(6))
        self.assertEqual(self.avisos, [('Bateria em 7%', True)])

    def test_carregando_avisa_em_80(self):
        for carga in (79, 80, 81):
            m.Janela.vigiar_bateria(self.j, bat(carga, 'Charging'))
        self.assertEqual(self.avisos, [('Bateria em 80%', None)])

    def test_abriu_carregando_acima_de_80_nada(self):
        m.Janela.vigiar_bateria(self.j, bat(95, 'Charging'))
        self.assertEqual(self.avisos, [])


class TestLoop(unittest.TestCase):
    def test_so_no_5o_minuto_seguido_e_uma_vez(self):
        loop = []

        class Leitor:
            t_antes = None

            def ler(self):
                return {20: P(20, 1, 'loopy', 'R', 7, 99.0, 0, m.UID, 'loopy')}
        j = types.SimpleNamespace(config={'aviso_loop': True}, modo='Normal', em_loop={}, leitor_loop=Leitor(), protegido=None,
                                  contra=types.SimpleNamespace(nunca=frozenset()), travados=m.Contramedidas(),
                                  notificar=lambda *a, **k: loop.append(a[1]))
        for _ in range(8):
            m.Janela.vigiar_loops(j)
        self.assertEqual(loop, ['loopy não larga a CPU'])
        j.modo = 'Jogo'
        m.Janela.vigiar_loops(j)
        self.assertEqual(j.em_loop, {})


class TestResumo(unittest.TestCase):
    def test_resumo_guarda_so_24_horas(self):
        f, agora = os.path.join(PASTA, 'resumo-teste.json'), time.time()
        m.salvar_resumo([(50, 45, agora - 25 * 3600), (51, 46, agora - 60), (52, 47, agora)], f)
        self.assertEqual([c for c, _, _ in m.carregar_resumo(f)], [51, 52])
        os.remove(f)

    def test_juntar_pelo_fim(self):
        self.assertEqual(m.juntar(list(range(12)), 5, lambda c: c[-1]), [6, 11])


class TestLeituraSimples(unittest.TestCase):
    def proc(self, pid, nome, cpu, cmd='', uid=1000):
        return P(pid, 1, nome, 'S', 1, cpu, 0, uid, cmd)

    def test_quem_usa_soma_o_programa_e_da_nome_de_gente(self):
        procs = [self.proc(1, 'java', 320, 'java -cp minecraft.jar'), self.proc(2, 'brave', 40), self.proc(3, 'brave', 40),
                 self.proc(4, 'bash', 1), self.proc(5, 'rngd', 48, uid=0)]
        topo, total = m.quem_usa(procs, 16, 1000)
        self.assertEqual(topo, [('Minecraft', 20.0), ('Brave', 5.0), ('Sistema', 3.0)])
        self.assertAlmostEqual(total, 28.0625)

    def test_situacao_diz_o_que_o_app_esta_fazendo(self):
        self.assertEqual(m.situacao(55, 84)[0], 'Tudo tranquilo')
        self.assertEqual(m.situacao(78, 84)[0], 'Esquentando')
        self.assertEqual(m.situacao(82, 84, freio=1)[0], 'Segurando o calor')
        self.assertIn('2 programas', m.situacao(88, 84, freio=2, pausados=2)[0])
        self.assertIn('desligadas', m.situacao(90, 84, ligada=False)[1])


if __name__ == '__main__':
    unittest.main()

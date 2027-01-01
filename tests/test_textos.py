import json
import unittest

from tests.apoio import m


class TestTextos(unittest.TestCase):
    def test_eventos_viram_linguagem_de_dev(self):
        casos = {
            '19:20:15 MONITOR freio subiu para 3,0 GHz a 87°C': 'CPU throttle: limite 3,0 GHz a 87°C',
            '19:20:45 MONITOR freio desceu para sem limite a 64°C': 'CPU throttle removido a 64°C',
            '10:00:00 MONITOR pausou brave (pid 4), travado em loop': 'Parada de processo: brave (pid 4, SIGSTOP) · travado em loop',
            '10:00:00 MONITOR retomou java (pid 4): esfriou': 'Processo retomado: java (pid 4, SIGCONT) · esfriou',
            '14:38:55 MONITOR ALERTA bateria em 20%': 'Alerta: bateria em 20%',
            '13:36:43 RETOMADO a 70°C': 'Guarda da sessão: processos retomados (SIGCONT) a 70°C',
        }
        for linha, esperado in casos.items():
            self.assertEqual(m.evento(linha)[2], esperado)
        self.assertEqual(m.cor_evento('Parada de processo: x'), 'quente')
        self.assertEqual(m.cor_evento('CPU throttle removido a 60°C'), 'frio')

    def test_logs_guardam_quem_disparou(self):
        linhas = [json.dumps(d) for d in (
            {'MESSAGE': 'Process 1 (brave) of user 1000 dumped core.', 'PRIORITY': '2',
             '_SYSTEMD_USER_UNIT': 'app-gnome-brave-browser-42.scope', '__REALTIME_TIMESTAMP': '2'},
            {'MESSAGE': 'deu ruim', 'PRIORITY': '3', '_SYSTEMD_UNIT': 'snap.spotify.spotify.service', '__REALTIME_TIMESTAMP': '1'},
            {'MESSAGE': 'só um aviso', 'PRIORITY': '4', 'SYSLOG_IDENTIFIER': 'gnome-shell', '__REALTIME_TIMESTAMP': '3'},
        )]
        logs = m.classificar_logs(linhas)
        self.assertEqual([(e['categoria'], e['origem']) for e in logs], [('Apps', 'brave-browser'), ('Outros', 'snap spotify')])
        self.assertEqual(logs[0]['texto'], 'Parada de aplicação: brave (core dump)')

    def test_insight_aponta_o_gargalo(self):
        self.assertIn('mais lento', m.insight(70, 84, nivel_freio=1, mhz_freio=3000))
        self.assertIn('placa de vídeo', m.insight(70, 84, uso_gpu=98))
        self.assertIn('processador é que está segurando', m.insight(70, 84, uso_gpu=40, cpu_jogo=120))
        self.assertIn('tela já mostra', m.insight(70, 84, fps=60, hz=60))
        self.assertTrue(m.insight(60, 84).startswith('Tudo folgado'))
        self.assertIn('tomada', m.insight(70, 84, uso_gpu=99, na_bateria=True))
        self.assertNotIn('shader', m.insight(70, 84, na_bateria=True, jogando=False))
        self.assertIn('modo Shaders', m.insight(78, 84, uso_gpu=99, modo_jogo='turbo'))
        self.assertIn('placa de vídeo', m.insight(78, 84, uso_gpu=99, modo_jogo='shaders'))
        self.assertIn('2 telas', m.insight(60, 84, uso_gpu=99, telas=2))

    def test_medidores_de_texto(self):
        self.assertEqual(m.barra_texto(50, 10), '━━━━━<span alpha="35%">─────</span>')
        self.assertEqual(m.faisca([40, 100]).count('<span'), 2)
        self.assertIn('█', m.faisca([100], 40, 100))
        self.assertIn('▂', m.faisca([70, 85])[:40])   # a escala acompanha os valores: o menor fica embaixo


if __name__ == '__main__':
    unittest.main()

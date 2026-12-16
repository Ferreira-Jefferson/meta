"""Rejeição no primeiro toque da máxima/mínima do dia anterior (WIN M1)."""
from dataclasses import dataclass, field
from datetime import time

from pesquisa.base import EstrategiaPesquisa

TESE = ("Máxima e mínima de ontem são os níveis de referência mais vistos do pregão: ali ficam ordens "
        "de realização de quem carregou a posição e liquidez passiva de quem opera faixa. Num dia que "
        "ABRE dentro da faixa de ontem, o primeiro toque nesses níveis tende a ser rejeitado (o rompimento "
        "falso é mais comum que o verdadeiro), e quem compra a máxima por rompimento paga ao passivo. "
        "Venda limite na máxima de ontem / compra limite na mínima, armada quando o preço chega a 0,10 ATR "
        "do nível; stop além do nível por fração do ATR diário (14 dias); alvo no meio da faixa de ontem. "
        "Pula o dia se a abertura estiver a mais de 0,6 ATR do fechamento anterior (rolagem de contrato: "
        "níveis de outro vencimento) ou fora da faixa de ontem. Um toque por lado por dia.")


@dataclass
class Estrategia(EstrategiaPesquisa):
    name: str = "ontem_rejeicao"
    stop_atr: float = 0.25
    alvo: str = "meio"          # "meio" = meio da faixa de ontem; "atr" = alvo_atr × ATR
    alvo_atr: float = 0.5
    proximidade_atr: float = 0.10
    gap_max_atr: float = 0.6
    ate: time = time(17, 0)
    ttl_entrada: int = 30
    _ok: bool = field(default=False, init=False)
    _niveis: tuple | None = field(default=None, init=False)
    _usado: set = field(default_factory=set, init=False)

    def inicio_do_dia(self, data):
        self._ok, self._niveis, self._usado = False, None, set()
        d = self.diarias
        if len(d) < 15:
            return
        ont = d.iloc[-1]
        atr = float((d["high"] - d["low"]).iloc[-14:].mean())
        self._niveis = (float(ont["high"]), float(ont["low"]), float(ont["close"]), atr)

    def decidir(self, brt, bar, posicoes):
        if self._niveis is None:
            return []
        h, l, c, atr = self._niveis
        if len(self.dia) == 1:
            ab = bar.open
            self._ok = abs(ab - c) <= self.gap_max_atr * atr and l < ab < h
        if not self._ok or posicoes or not self.pode_entrar or brt.time() >= self.ate:
            return []
        meio = (h + l) / 2
        prox = self.proximidade_atr * atr
        stop = self.stop_atr * atr
        if "short" not in self._usado and bar.high >= h - prox and bar.high < h:
            self._usado.add("short")
            alvo = (h - meio) if self.alvo == "meio" else self.alvo_atr * atr
            return [self.limite("short", h, stop, alvo, motivo="rej_max")]
        if "long" not in self._usado and bar.low <= l + prox and bar.low > l:
            self._usado.add("long")
            alvo = (meio - l) if self.alvo == "meio" else self.alvo_atr * atr
            return [self.limite("long", l, stop, alvo, motivo="rej_min")]
        return []


VARIANTES = {
    "a": {},                                        # stop 0,25 ATR, alvo meio da faixa
    "b": {"stop_atr": 0.40},                        # stop mais largo
    "c": {"alvo": "atr", "alvo_atr": 0.5},          # alvo fixo 0,5 ATR
    "d": {"ate": time(12, 0)},                      # só manhã
}

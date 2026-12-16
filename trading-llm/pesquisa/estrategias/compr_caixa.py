"""Rompimento de compressão: caixa estreita intradiária, entrada no reteste da borda rompida."""
from dataclasses import dataclass, field

from pesquisa.base import EstrategiaPesquisa

TESE = ("Uma consolidação curta (N barras de M1 com faixa pequena frente à faixa diária média) acumula "
        "ordens dos dois lados: quem opera a faixa deixa stops agrupados logo além das bordas, e quem "
        "espera rompimento deixa ordens de entrada no mesmo lugar. Quando o preço fecha fora da caixa, "
        "esses stops/entradas disparam juntos e o desequilíbrio empurra o preço na direção do rompimento; "
        "o reteste da borda rompida é a liquidez residual (quem vendeu a faixa sai no zero a zero). "
        "Entrada por limite na borda rompida; a caixa estreita permite stop curto de volta para dentro "
        "dela (rompimento que volta ao meio da caixa falhou); alvo longo em múltiplo do stop (>= 2x). "
        "Quem perde: quem vende topo/compra fundo da faixa e é stopado no rompimento.")


@dataclass
class Estrategia(EstrategiaPesquisa):
    name: str = "compr_caixa"
    n_caixa: int = 20            # barras da consolidação
    frac_atr: float = 0.10       # faixa da caixa <= frac_atr x faixa diária média (14 dias)
    frac_stop: float = 0.5       # stop = frac_stop x altura da caixa (0,5 = meio da caixa; 1,0 = borda oposta)
    stop_min: float = 100.0
    stop_max: float = 240.0      # risco <= ~5% do caixa com 1 contrato
    alvo_mult: float = 2.0       # alvo = alvo_mult x stop
    ttl: int = 10                # prazo da ordem de reteste (barras M1 = minutos)

    _hi: list = field(default_factory=list, init=False)
    _lo: list = field(default_factory=list, init=False)
    _atr: float | None = field(default=None, init=False)
    _espera_ate: int = field(default=-1, init=False)
    _i: int = field(default=0, init=False)

    def inicio_do_dia(self, data):
        self._hi, self._lo, self._atr, self._espera_ate, self._i = [], [], None, -1, 0

    def _faixa_media(self):
        d = self.diarias
        if len(d) < 5:
            return None
        d = d.tail(14)
        return float((d["high"] - d["low"]).mean())

    def decidir(self, brt, bar, posicoes):
        if self._atr is None:
            self._atr = self._faixa_media()
        n = self.n_caixa
        hi_prev, lo_prev = self._hi[-n:], self._lo[-n:]
        self._hi.append(bar.high)
        self._lo.append(bar.low)
        self._i += 1
        if posicoes:
            self._espera_ate = self._i      # depois de sair, a caixa precisa se formar de novo
            return []
        if self._atr is None or len(hi_prev) < n or self._i <= self._espera_ate or not self.pode_entrar:
            return []
        # a caixa não pode conter barras de antes do fim da última ordem/posição
        if self._i - n <= self._espera_ate:
            return []
        topo, fundo = max(hi_prev), min(lo_prev)
        h = topo - fundo
        if h <= 0 or h > self.frac_atr * self._atr:
            return []
        stop = min(max(self.frac_stop * h, self.stop_min), self.stop_max)
        alvo = self.alvo_mult * stop
        if bar.close > topo + self.tick_size:
            o = self.limite("long", topo, stop, alvo, ttl=self.ttl, motivo="compr_long")
        elif bar.close < fundo - self.tick_size:
            o = self.limite("short", fundo, stop, alvo, ttl=self.ttl, motivo="compr_short")
        else:
            return []
        if o is None:
            return []
        self._espera_ate = self._i + self.ttl
        return [o]


VARIANTES = {
    "a": {},
    "b": {"alvo_mult": 3.0},
    "c": {"n_caixa": 30, "frac_atr": 0.12},
    "d": {"frac_stop": 1.0},
}

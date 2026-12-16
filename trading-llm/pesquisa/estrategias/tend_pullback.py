"""Pullback dentro de tendência intradiária: compra o recuo depois de uma máxima nova num dia de alta (e o
espelho na baixa), stop curto além do recuo, alvo no reteste do extremo ou além dele."""
from dataclasses import dataclass, field

from pesquisa.base import EstrategiaPesquisa

TESE = ("Num dia que já se deslocou da abertura em fração relevante do ATR diário e segue do lado certo da "
        "VWAP do dia, quem está posicionado no lado da tendência (institucional executando ordem grande por "
        "VWAP/TWAP) usa os recuos para completar a posição, e os vendidos atrasados que entraram no topo "
        "recompram quando o recuo para. Por isso um recuo de profundidade fixa após cada extremo novo tende a "
        "ser comprado e o preço volta a testar o extremo. Entrada: ordem-limite a D pontos do extremo recém-feito "
        "(prazo 20 barras, renovada a cada extremo novo), stop curto (150-220 pts) além do recuo: se o recuo "
        "passa disso, a tendência perdeu a defesa. Alvo = reteste do extremo (2x o stop) ou além dele (3x). "
        "Tendência definida só com o que já aconteceu no dia: deslocamento desde a abertura >= k*ATR(14) e preço "
        "do lado da VWAP; na variante estrutural, as últimas 3 barras M5 fechadas com máximas e mínimas "
        "crescentes (decrescentes na baixa). Simétrico nos dois lados.")


@dataclass
class Estrategia(EstrategiaPesquisa):
    name: str = "tend_pullback"
    modo: str = "atr"           # "atr" = deslocamento desde a abertura; "m5" = topos/fundos crescentes em M5
    k_atr: float = 0.3          # deslocamento mínimo (abertura -> extremo) em múltiplos do ATR diário
    recuo_pts: float = 300.0    # distância da entrada ao extremo recém-feito
    stop_pts: float = 150.0
    alvo_pts: float = 300.0
    ttl_entrada: int = 20
    _abertura: float | None = field(default=None, init=False)
    _hi: float | None = field(default=None, init=False)
    _lo: float | None = field(default=None, init=False)
    _pv: float = field(default=0.0, init=False)
    _v: float = field(default=0.0, init=False)
    _atr: float | None = field(default=None, init=False)
    _m5: list = field(default_factory=list, init=False)      # barras M5 fechadas: (high, low)
    _m5_atual: list | None = field(default=None, init=False)  # [chave, high, low]

    def inicio_do_dia(self, data):
        self._abertura = self._hi = self._lo = None
        self._pv = self._v = 0.0
        self._m5, self._m5_atual = [], None
        d = self.diarias
        self._atr = float((d["high"] - d["low"]).tail(14).mean()) if len(d) >= 5 else None

    def _atualiza_m5(self, brt, bar):
        chave = brt.floor("5min")
        if self._m5_atual is None or self._m5_atual[0] != chave:
            if self._m5_atual is not None:
                self._m5.append((self._m5_atual[1], self._m5_atual[2]))
            self._m5_atual = [chave, bar.high, bar.low]
        else:
            self._m5_atual[1] = max(self._m5_atual[1], bar.high)
            self._m5_atual[2] = min(self._m5_atual[2], bar.low)

    def _tendencia(self, lado, vwap, close):
        if lado == "long" and close <= vwap:
            return False
        if lado == "short" and close >= vwap:
            return False
        if self.modo == "atr":
            if self._atr is None:
                return False
            desloc = (self._hi - self._abertura) if lado == "long" else (self._abertura - self._lo)
            return desloc >= self.k_atr * self._atr
        if len(self._m5) < 3:
            return False
        h = [x[0] for x in self._m5[-3:]]
        lo = [x[1] for x in self._m5[-3:]]
        if lado == "long":
            return h[0] < h[1] < h[2] and lo[0] < lo[1] < lo[2]
        return h[0] > h[1] > h[2] and lo[0] > lo[1] > lo[2]

    def decidir(self, brt, bar, posicoes):
        if self._abertura is None:
            self._abertura = bar.open
        novo_hi = self._hi is None or bar.high > self._hi
        novo_lo = self._lo is None or bar.low < self._lo
        self._hi = bar.high if self._hi is None else max(self._hi, bar.high)
        self._lo = bar.low if self._lo is None else min(self._lo, bar.low)
        tp = (bar.high + bar.low + bar.close) / 3.0
        vol = max(float(bar.volume), 1.0)
        self._pv += tp * vol
        self._v += vol
        vwap = self._pv / self._v
        self._atualiza_m5(brt, bar)
        if posicoes or not self.pode_entrar:
            return []
        if novo_hi and not novo_lo and self._tendencia("long", vwap, bar.close):
            return [self.limite("long", self._hi - self.recuo_pts, self.stop_pts, self.alvo_pts,
                                motivo="tend_pb_long")]
        if novo_lo and not novo_hi and self._tendencia("short", vwap, bar.close):
            return [self.limite("short", self._lo + self.recuo_pts, self.stop_pts, self.alvo_pts,
                                motivo="tend_pb_short")]
        return []


VARIANTES = {
    "a": {},                                                    # ATR 0,3; recuo 300, stop 150, alvo 300 (reteste)
    "b": {"alvo_pts": 450.0},                                   # idem, alvo 3x stop (além do extremo)
    "c": {"stop_pts": 220.0, "alvo_pts": 450.0},                # stop maior (~4,5% do caixa), alvo ~2x
    "d": {"modo": "m5"},                                        # tendência estrutural M5, geometria de a
}

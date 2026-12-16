//+------------------------------------------------------------------+
//| WinMomentum.mq5                                                  |
//| EA INDEPENDENTE para o MINI INDICE (WIN): rompimento de          |
//| CONTINUACAO da abertura + TRAILING STOP. NAO roda dentro do      |
//| WinMaestro -- e' um robo autonomo, com logica, limites, stop     |
//| diario e gestao de risco PROPRIOS.                               |
//|                                                                  |
//| v1.00 (2026-11-26). Estrategia validada em Python (pesquisa      |
//|   motor_td / momentum_trade / trailing), protocolo               |
//|   IS/OOS/Virgem/Forward, deslize 10 pts/ponta, R$1.000, 1 ctr.   |
//|                                                                  |
//| REGRA:                                                           |
//|  - Referencia P = ABERTURA do continuo (09:00).                 |
//|  - 1o movimento de GatilhoPts (100) a partir de P, ATE' 11:00:  |
//|      rompeu PRA CIMA  (P+100) -> COMPRA a mercado                |
//|      rompeu PRA BAIXO (P-100) -> VENDA  a mercado                |
//|    (nao existe buy-stop nativo util aqui; a entrada e' a mercado |
//|     no instante do rompimento -- e' o custo medido com deslize.) |
//|  - Stop inicial = TrailPts (450) do preco de entrada.            |
//|  - TRAILING: conforme o preco faz novo extremo favoravel, o stop |
//|    sobe para (extremo -/+ TrailPts) e NUNCA afrouxa.             |
//|  - UMA operacao por pregao, sem reentrada. Zera a mercado no fim.|
//|  - 1 contrato fixo. Stop diario proprio (PerdaDiaMaxBRL).        |
//|  - Nao opera a 1a sessao em/depois do vencimento (rolagem WIN$N).|
//|                                                                  |
//| RESULTADO DO BACKTEST (nao e' promessa): positivo em IS, OOS,    |
//| Virgem e Forward; pior trade -R$92 (respeita -R$100/dia); 5/6    |
//| anos positivos. E' SEGUIDOR DE TENDENCIA -- depende do ano ter   |
//| tendencia (2023 perdeu, 2026 carregou o lucro). NAO validado em  |
//| dinheiro real: este EA existe para GERAR esse dado pra frente.   |
//+------------------------------------------------------------------+
#property copyright "WinMomentum"
#property version   "1.00"
#property strict

#include <Trade\Trade.mqh>

input double GatilhoPts       = 100;      // 1o movimento da abertura que arma a direcao (H)
input double TrailPts         = 450;      // stop inicial E distancia do trailing (T)
input int    GatilhoHoraLim   = 11;       // o rompimento tem que ocorrer ATE' esta hora (BRT)...
input int    GatilhoMinLim    = 0;        // ...e minuto; passou disso sem romper, nao opera o dia
input int    AberturaHora     = 9;        // hora da abertura do continuo (referencia P)
input int    AberturaMin      = 0;        // minuto da abertura
input int    FimContinuoMin   = 565;      // minutos do fim do continuo desde a abertura (565 = 18:25)
input int    FlattenHora      = 18;       // zera a partir desta hora...
input int    FlattenMinuto    = 20;       // ...e minuto (limitado a fim do continuo - 5 min)
input double Contratos        = 1.0;      // tamanho fixo (estrategia validada com 1)
input double PerdaDiaMaxBRL   = 100.0;    // stop diario em R$: bloqueia nova entrada no dia (0 = desligado)
input bool   EvitarVencimento = true;     // nao opera a 1a sessao em/depois do vencimento do WIN$N
input int    ServerGMTOffsetH = 0;        // horas a SOMAR ao relogio do servidor p/ obter Brasilia (0 = servidor ja' BRT)
input bool   RegimeAutomatico = true;     // antes de 2024-03-11, no verao dos EUA, o continuo acabava 17:55
input ulong  MagicNumber      = 80081126; // identifica as ordens deste robo (nao colide com os do maestro)

CTrade trade;

long   g_dkey     = -1;     // dia (BRT) em curso
double g_P        = 0.0;    // referencia: abertura do continuo (0 = ainda nao capturada)
bool   g_decidido = false;  // dia ja' resolvido (operou OU passou da janela/stop diario)
double g_best     = 0.0;    // extremo favoravel desde a entrada (p/ o trailing)
int    g_lado     = 0;      // +1 compra, -1 venda (da posicao viva)

const string COM_ENT = "wmom E";

//+------------------------------------------------------------------+
//| Tempo: converte o relogio do servidor para Brasilia (BRT).       |
//+------------------------------------------------------------------+
int LocalSec(datetime srv)   // segundos do dia (BRT)
{
   return (int)((((long)srv + (long)ServerGMTOffsetH * 3600) % 86400 + 86400) % 86400);
}
long DateKey(datetime srv)   // meia-noite BRT como "chave de dia"
{
   return (((long)srv + (long)ServerGMTOffsetH * 3600) / 86400) * 86400;
}
datetime DiaSrv(long key)    // meia-noite BRT da chave, no relogio do servidor
{
   return (datetime)(key - (long)ServerGMTOffsetH * 3600);
}

// Vencimento do WIN de um mes par: quarta-feira mais proxima do dia 15.
datetime VencimentoWIN(int ano, int mes)
{
   MqlDateTime d; ZeroMemory(d);
   d.year = ano; d.mon = mes; d.day = 15;
   datetime t15 = StructToTime(d);
   TimeToStruct(t15, d);
   int dif = 3 - d.day_of_week;           // 3 = quarta
   if(dif > 3) dif -= 7;
   if(dif < -3) dif += 7;
   return t15 + dif * 86400;
}
datetime DomingoDoMes(int ano, int mes, int dia)
{
   MqlDateTime d; ZeroMemory(d);
   d.year = ano; d.mon = mes; d.day = dia;
   datetime t = StructToTime(d);
   TimeToStruct(t, d);
   return t + ((7 - d.day_of_week) % 7) * 86400;
}
bool VeraoEUA(long key)      // 2o domingo de marco ate' 1o domingo de novembro
{
   MqlDateTime d; TimeToStruct((datetime)key, d);
   datetime ini = DomingoDoMes(d.year, 3, 8);
   datetime fim = DomingoDoMes(d.year, 11, 1);
   return (datetime)key >= ini && (datetime)key < fim;
}
int FimContinuo(long key)
{
   int fim = FimContinuoMin;
   if(RegimeAutomatico && key < (long)D'2024.03.11' && VeraoEUA(key) && fim > 535) fim = 535;
   return fim;
}
int FlattenSec(long key)     // segundo (BRT) a partir do qual zera
{
   int cfg = FlattenHora * 3600 + FlattenMinuto * 60;
   int lim = AberturaHora * 3600 + AberturaMin * 60 + (FimContinuo(key) - 5) * 60;
   return MathMin(cfg, lim);
}

//+------------------------------------------------------------------+
//| Precos e posicao.                                                |
//+------------------------------------------------------------------+
double TickSize()
{
   double tk = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   return tk > 0.0 ? tk : 5.0;
}
double Arredonda(double preco)
{
   double tk = TickSize();
   return NormalizeDouble(MathRound(preco / tk) * tk, _Digits);
}

bool PosicaoNossa(ulong &ticket, ENUM_POSITION_TYPE &tipo, double &preco, double &vol)
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong tk = PositionGetTicket(i);
      if(tk == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != MagicNumber) continue;
      ticket = tk;
      tipo   = (ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE);
      preco  = PositionGetDouble(POSITION_PRICE_OPEN);
      vol    = PositionGetDouble(POSITION_VOLUME);
      return true;
   }
   return false;
}

int PendentesNossas(const string com, bool apagar)
{
   int n = 0;
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong tk = OrderGetTicket(i);
      if(tk == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol) continue;
      if((ulong)OrderGetInteger(ORDER_MAGIC) != MagicNumber) continue;
      if(com != "" && OrderGetString(ORDER_COMMENT) != com) continue;
      n++;
      if(apagar) trade.OrderDelete(tk);
   }
   return n;
}

// Resultado REALIZADO (R$) do dia para este magic (fecha o stop diario).
double RealizadoDia(long key)
{
   datetime ini = DiaSrv(key);
   if(!HistorySelect(ini, ini + 86400)) return 0.0;
   double soma = 0.0;
   int n = HistoryDealsTotal();
   for(int i = 0; i < n; i++)
   {
      ulong tk = HistoryDealGetTicket(i);
      if(tk == 0) continue;
      if((ulong)HistoryDealGetInteger(tk, DEAL_MAGIC) != MagicNumber) continue;
      if(HistoryDealGetString(tk, DEAL_SYMBOL) != _Symbol) continue;
      soma += HistoryDealGetDouble(tk, DEAL_PROFIT)
            + HistoryDealGetDouble(tk, DEAL_SWAP)
            + HistoryDealGetDouble(tk, DEAL_COMMISSION);
   }
   return soma;
}

// Captura P = abertura (open) da 1a barra M1 do dia (09:00). false = ainda nao disponivel.
bool CapturaP(datetime now, long key)
{
   int abre = AberturaHora * 3600 + AberturaMin * 60;
   datetime dia0 = DiaSrv(key);
   MqlRates r[];
   int n = CopyRates(_Symbol, PERIOD_M1, dia0, now, r);
   if(n < 1) return false;
   if(r[0].time != dia0 + abre) return false;   // 1a barra nao e' a abertura (EA ligado tarde/feriado)
   g_P = r[0].open;
   return true;
}

// key e' a 1a sessao em/depois de um vencimento do WIN$N (rolagem = degrau de preco, corrompe P)?
bool PrimeiraSessaoPosVencimento(long key)
{
   datetime dia0 = DiaSrv(key);
   MqlRates p[];
   int np = CopyRates(_Symbol, PERIOD_M1, dia0 - 7 * 86400, dia0 - 1, p);
   if(np < 1) return false;                      // sem dado anterior: nao bloqueia
   long key_ant = DateKey(p[np - 1].time);
   MqlDateTime a, h; TimeToStruct((datetime)key_ant, a); TimeToStruct((datetime)key, h);
   int ano = a.year, mes = a.mon;
   while(ano < h.year || (ano == h.year && mes <= h.mon))
   {
      if(mes % 2 == 0)
      {
         datetime v = VencimentoWIN(ano, mes);
         if((long)v > key_ant && (long)v <= key) return true;
      }
      mes++; if(mes > 12) { mes = 1; ano++; }
   }
   return false;
}

//+------------------------------------------------------------------+
int OnInit()
{
   if(GatilhoPts <= 0.0 || TrailPts <= 0.0)
   {
      Print("ERRO: GatilhoPts > 0 e TrailPts > 0.");
      return INIT_PARAMETERS_INCORRECT;
   }
   trade.SetExpertMagicNumber(MagicNumber);
   trade.SetTypeFilling(ORDER_FILLING_RETURN);
   trade.SetDeviationInPoints(50);   // entrada a mercado no rompimento: aceita deslize (o backtest ja' cobrou)
   return INIT_SUCCEEDED;
}

void Zerar()
{
   ulong tk; ENUM_POSITION_TYPE tp; double pr, vol;
   if(PosicaoNossa(tk, tp, pr, vol))
      if(!trade.PositionClose(tk))
         PrintFormat("Zerar: falhou (%d %s)", trade.ResultRetcode(), trade.ResultRetcodeDescription());
   PendentesNossas("", true);
}

void Entrar(int lado, double ask, double bid)
{
   double entrada = (lado > 0) ? ask : bid;
   double sl = Arredonda(lado > 0 ? entrada - TrailPts : entrada + TrailPts);
   bool ok = (lado > 0)
      ? trade.Buy(Contratos, _Symbol, 0.0, sl, 0.0, COM_ENT)
      : trade.Sell(Contratos, _Symbol, 0.0, sl, 0.0, COM_ENT);
   if(!ok)
   {
      PrintFormat("Entrada rejeitada: %d %s", trade.ResultRetcode(), trade.ResultRetcodeDescription());
      return;                        // nao marca decidido: tenta de novo no proximo tick
   }
   g_decidido = true; g_lado = lado; g_best = entrada;
   PrintFormat("%s a mercado: P=%.0f gatilho=%.0f entrada~%.0f stop=%.0f (trail %.0f pts).",
               lado > 0 ? "COMPRA" : "VENDA", g_P, GatilhoPts, entrada, sl, TrailPts);
}

// Posicao aberta: sobe o stop com o extremo favoravel (nunca afrouxa).
void GerirTrailing(ulong tk, ENUM_POSITION_TYPE tp, double entrada)
{
   if(!PositionSelectByTicket(tk)) return;
   int lado = (tp == POSITION_TYPE_BUY) ? +1 : -1;
   if(g_lado == 0) { g_lado = lado; g_best = entrada; }   // EA reiniciou com posicao aberta
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double favor = (lado > 0) ? bid : ask;                 // preco que REALIZA o lucro
   if(lado > 0) g_best = MathMax(g_best, favor);
   else         g_best = MathMin(g_best, favor);
   double novo  = Arredonda(lado > 0 ? g_best - TrailPts : g_best + TrailPts);
   double atual = PositionGetDouble(POSITION_SL);
   bool melhora = (atual == 0.0) || (lado > 0 ? novo > atual : novo < atual);
   if(melhora && MathAbs(novo - atual) >= TickSize() * 0.5)
      trade.PositionModify(tk, novo, 0.0);
}

//+------------------------------------------------------------------+
void OnTick()
{
   datetime now = TimeCurrent();
   long key = DateKey(now);
   if(key != g_dkey)
   {
      g_dkey = key; g_P = 0.0; g_decidido = false; g_best = 0.0; g_lado = 0;
   }
   int sec = LocalSec(now);

   ulong tk; ENUM_POSITION_TYPE tp; double pr, vol;
   bool tem = PosicaoNossa(tk, tp, pr, vol);

   // Fim do dia: zera a mercado e limpa pendentes. Nunca dentro do call.
   if(sec >= FlattenSec(key))
   {
      if(tem || PendentesNossas("", false) > 0) Zerar();
      return;
   }

   // Em posicao: so' o trailing manda.
   if(tem) { GerirTrailing(tk, tp, pr); return; }
   g_lado = 0; g_best = 0.0;

   if(g_decidido) return;

   int abre = AberturaHora * 3600 + AberturaMin * 60;
   if(sec < abre) return;                              // antes da abertura

   // Captura a referencia P na abertura (e barra o dia de rolagem).
   if(g_P == 0.0)
   {
      if(!CapturaP(now, key)) return;                  // 1a barra ainda nao existe: espera
      if(EvitarVencimento && PrimeiraSessaoPosVencimento(key))
      {
         Print("Sem operar: 1a sessao pos-vencimento (rolagem do WIN$N).");
         g_decidido = true; return;
      }
   }

   // Passou da janela do gatilho sem romper -> nao opera o dia.
   if(sec >= GatilhoHoraLim * 3600 + GatilhoMinLim * 60) { g_decidido = true; return; }

   // Stop diario proprio (belt-and-suspenders: 1 trade/dia ja' limita a perda ao stop).
   if(PerdaDiaMaxBRL > 0.0 && RealizadoDia(key) <= -PerdaDiaMaxBRL) { g_decidido = true; return; }

   // Detecta o rompimento de GatilhoPts a partir de P.
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   if(ask <= 0.0 || bid <= 0.0) return;
   int lado = 0;
   if(ask >= g_P + GatilhoPts)      lado = +1;         // rompeu pra cima  -> compra
   else if(bid <= g_P - GatilhoPts) lado = -1;         // rompeu pra baixo -> venda
   if(lado == 0) return;

   Entrar(lado, ask, bid);
}
//+------------------------------------------------------------------+

//+------------------------------------------------------------------+
//| Simulador.mqh - operacao MANUAL (COMPRA / VENDA / ZERAR) para    |
//| acoplar em QUALQUER EA e usar junto dele no Testador visual.     |
//|                                                                  |
//| O Testador roda um EA so'; entao o simulador vira modulo do EA   |
//| que voce ja' esta testando. Atraso de envio e deslize de preco   |
//| sorteados, stop/alvo arrastaveis, setas dos negocios - tudo como |
//| no WinSimulador.mq5 (de onde este codigo foi tirado).            |
//|                                                                  |
//| COMO ACOPLAR (4 linhas no EA hospedeiro)                         |
//|   #include "Simulador/Simulador.mqh"          // junto dos include|
//|   OnInit():              Sim::Init();                            |
//|   OnTick():              Sim::Tick();                            |
//|   OnDeinit():            Sim::Deinit();                          |
//|   OnTradeTransaction():  Sim::Negocio(t, req, res);              |
//|                                                                  |
//| CUIDADOS                                                         |
//|  - As ordens manuais usam o magic SimMagic, diferente do EA.     |
//|  - Em conta NETTING (Rico/Clear) so' existe UMA posicao por      |
//|    simbolo: a mao manual soma/reduz/vira a posicao do EA, e o EA |
//|    pode se confundir (a escada nao entra enquanto houver posicao |
//|    de outro magic). Para os dois conviverem sem se misturar, use |
//|    conta HEDGING no Testador.                                    |
//|  - Stop/alvo do simulador valem para a posicao do simbolo inteira|
//|    (PositionSelect), inclusive a que o EA abriu: nao arraste as  |
//|    linhas enquanto o EA estiver posicionado.                     |
//|  - WIN$/WIN$N nao tem bid/ask: teste no contrato (ex. WINV26).   |
//|  - Painel proprio em rotulos; nao usa Comment(), entao nao apaga |
//|    o painel do EA hospedeiro.                                    |
//+------------------------------------------------------------------+
#include <Trade\Trade.mqh>

input double SimLote               = 1;      // Contratos por clique (ajustavel no grafico)
input double SimStopPts            = 0;      // Stop inicial: perda em pontos a partir do preco medio (0 = sem stop)
input double SimAlvoPts            = 0;      // Alvo inicial: lucro em pontos a partir do preco medio (0 = sem alvo)
input double SimPassoPts           = 50;     // Quanto cada clique em - / + muda o stop/alvo (pontos)
input int    SimAtrasoMinMs        = 50;     // Atraso normal minimo entre clique e execucao (ms)
input int    SimAtrasoMaxMs        = 300;    // Atraso normal maximo (ms)
input double SimProbPico           = 0.05;   // Chance de um pico de atraso (rede/corretora lenta)
input int    SimPicoMinMs          = 500;    // Pico minimo (ms)
input int    SimPicoMaxMs          = 1500;   // Pico maximo (ms)
input double SimProbDeslizeMercado = 0.3333; // Chance de deslize na COMPRA/VENDA/ZERAR (1 em 3)
input double SimProbDeslizeStop    = 0.3333; // Chance de deslize quando o STOP executa
input double SimProbDeslizeAlvo    = 0.3333; // Chance de deslize quando o ALVO executa
input int    SimDeslizeMaxTicks    = 3;      // Deslize maximo em ticks (sorteio favorece 1 tick)
input int    SimSemente            = 0;      // Semente do sorteio (0 = diferente a cada teste)
input ulong  SimMagic        = 80100701; // Codigo que identifica as ordens deste EA
input string SimRoteiro            = "";     // Teste automatico: "HH:MM COMPRA,HH:MM ZERAR" (vazio = desligado)

namespace Sim
{
#define SIMX_BTN_C  "SIM_BTN_COMPRA"
#define SIMX_BTN_V  "SIM_BTN_VENDA"
#define SIMX_BTN_Z  "SIM_BTN_ZERAR"
#define SIMX_ED_L   "SIM_ED_LOTE"
#define SIMX_ED_S   "SIM_ED_STOP"
#define SIMX_ED_A   "SIM_ED_ALVO"
#define SIMX_LB_L   "SIM_LB_LOTE"
#define SIMX_LB_S   "SIM_LB_STOP"
#define SIMX_LB_A   "SIM_LB_ALVO"
#define SIMX_BT_LM  "SIM_BT_LOTE_MENOS"
#define SIMX_BT_LP  "SIM_BT_LOTE_MAIS"
#define SIMX_BT_SM  "SIM_BT_STOP_MENOS"
#define SIMX_BT_SP  "SIM_BT_STOP_MAIS"
#define SIMX_BT_AM  "SIM_BT_ALVO_MENOS"
#define SIMX_BT_AP  "SIM_BT_ALVO_MAIS"

CTrade   trade;
bool     g_tester       = false;

// Valores vigentes de lote/stop/alvo. Ficam no EA, nao no texto do campo:
// no grafico do Testador o OBJ_EDIT perdia o valor ao clicar no campo vizinho.
double   g_lote         = 0;
// Stop e alvo = RESULTADO em pontos a partir do preco medio, com sinal:
// stop -300 = sai com 300 de perda; stop +50 = passou da entrada e trava 50 de lucro.
// alvo +200 = sai com 200 de lucro; alvo -50 = sai reduzindo a perda.
double   g_stop         = 0;
double   g_alvo         = 0;
bool     g_stop_on      = false;  // false = sem stop
bool     g_alvo_on      = false;  // false = sem alvo

int      g_pend         = 0;      // ordem em transito: 1 compra, -1 venda, 2 zerar, 0 nenhuma
long     g_pend_req_msc = 0;      // instante do clique (ms do tick)
long     g_pend_exe_msc = 0;      // instante em que a ordem "chega" (ms do tick)
double   g_pend_ref     = 0;      // preco na tela no clique
int      g_pend_atraso  = 0;

// Ordem ja' enviada, esperando o negocio (em bolsa ela executa no tick seguinte)
int      g_env_acao     = 0;
double   g_env_ref      = 0;
int      g_env_atraso   = 0;
bool     g_reancorar    = false;  // conferir stop/alvo da posicao no proximo tick
bool     g_ajuste_manual = false; // ultimo stop/alvo veio do - / + com posicao aberta
string   g_ult_modif    = "";     // ultimo sl/tp que a corretora recusou (evita repetir a cada tick)
double   g_pos_sl       = 0;      // stop/alvo da posicao no ultimo tick
double   g_pos_tp       = 0;

double   g_custo_desl   = 0;      // R$ cobrados de deslize
int      g_n_desl       = 0;
int      g_n_exec       = 0;
string   g_ultimo       = "";

//+------------------------------------------------------------------+
// Posicao aberta pelo SIMULADOR (magic SimMagic). Deixa selecionada para os
// PositionGet*. A posicao do EA hospedeiro nunca e' tocada: nem stop/alvo, nem zerar.
bool MinhaPosicao()
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong tk = PositionGetTicket(i);
      if(tk == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != SimMagic) continue;
      return true;
   }
   return false;
}

double Rand01() { return MathRand() / 32768.0; }

int RandInt(int a, int b)
{
   if(b <= a) return a;
   return a + (int)MathFloor(Rand01() * (b - a + 1));
}

int SorteiaAtraso()
{
   if(Rand01() < SimProbPico) return RandInt(SimPicoMinMs, SimPicoMaxMs);
   return RandInt(SimAtrasoMinMs, SimAtrasoMaxMs);
}

// 0 = sem deslize; senao 1..DeslizeMaxTicks, com u^2 puxando para 1 tick
int SorteiaDeslize(double prob)
{
   if(SimDeslizeMaxTicks <= 0 || Rand01() >= prob) return 0;
   double u = Rand01();
   return 1 + (int)MathFloor(u * u * SimDeslizeMaxTicks);
}

double TickSize() { return SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE); }

double NormPreco(double p)
{
   double tk = TickSize();
   if(tk <= 0) return p;
   return NormalizeDouble(MathRound(p / tk) * tk, _Digits);
}

double NormVolume(double v)
{
   double st = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double mn = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double mx = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(st > 0) v = MathFloor(v / st + 1e-9) * st;
   if(v < mn) v = mn;
   if(mx > 0 && v > mx) v = mx;
   return v;
}

// Na abertura (leilao) os ticks reais da B3 vem sem compra/venda no livro
// (bid/ask = 0 ou cruzados) e o Testador executaria a mercado a preco 0.
bool LivroValido(const MqlTick &tk) { return tk.bid > 0 && tk.ask > 0 && tk.ask >= tk.bid; }

string NomeAcao(int acao) { return acao == 1 ? "COMPRA" : (acao == -1 ? "VENDA" : "ZERAR"); }

//+------------------------------------------------------------------+
void CriaBotao(string nome, string texto, int x, int y, color fundo, int w = 90, int h = 32)
{
   ObjectCreate(0, nome, OBJ_BUTTON, 0, 0, 0);
   ObjectSetInteger(0, nome, OBJPROP_CORNER, CORNER_LEFT_LOWER);
   ObjectSetInteger(0, nome, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, nome, OBJPROP_YDISTANCE, y);
   ObjectSetInteger(0, nome, OBJPROP_XSIZE, w);
   ObjectSetInteger(0, nome, OBJPROP_YSIZE, h);
   ObjectSetString (0, nome, OBJPROP_TEXT, texto);
   ObjectSetString (0, nome, OBJPROP_FONT, "Arial Bold");
   ObjectSetInteger(0, nome, OBJPROP_FONTSIZE, 10);
   ObjectSetInteger(0, nome, OBJPROP_COLOR, clrWhite);
   ObjectSetInteger(0, nome, OBJPROP_BGCOLOR, fundo);
   ObjectSetInteger(0, nome, OBJPROP_STATE, false);
   ObjectSetInteger(0, nome, OBJPROP_SELECTABLE, false);
}

// Campo so' de exibicao, com botoes - / + dos lados
void CriaCampo(string nome, string rotulo, string nomeRotulo, string btMenos, string btMais, int x, int y)
{
   ObjectCreate(0, nomeRotulo, OBJ_LABEL, 0, 0, 0);
   ObjectSetInteger(0, nomeRotulo, OBJPROP_CORNER, CORNER_LEFT_LOWER);
   ObjectSetInteger(0, nomeRotulo, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, nomeRotulo, OBJPROP_YDISTANCE, y + 18);
   ObjectSetString (0, nomeRotulo, OBJPROP_TEXT, rotulo);
   ObjectSetInteger(0, nomeRotulo, OBJPROP_FONTSIZE, 8);
   ObjectSetInteger(0, nomeRotulo, OBJPROP_COLOR, clrSilver);
   ObjectSetInteger(0, nomeRotulo, OBJPROP_SELECTABLE, false);

   CriaBotao(btMenos, "-", x, y, clrDimGray, 22, 20);

   ObjectCreate(0, nome, OBJ_EDIT, 0, 0, 0);
   ObjectSetInteger(0, nome, OBJPROP_CORNER, CORNER_LEFT_LOWER);
   ObjectSetInteger(0, nome, OBJPROP_XDISTANCE, x + 22);
   ObjectSetInteger(0, nome, OBJPROP_YDISTANCE, y);
   ObjectSetInteger(0, nome, OBJPROP_XSIZE, 46);
   ObjectSetInteger(0, nome, OBJPROP_YSIZE, 20);
   ObjectSetInteger(0, nome, OBJPROP_ALIGN, ALIGN_CENTER);
   ObjectSetInteger(0, nome, OBJPROP_COLOR, clrBlack);
   ObjectSetInteger(0, nome, OBJPROP_BGCOLOR, clrWhite);
   // No Testador visual o texto digitado NAO chega ao EA (medido: so' cliques de botao
   // chegam; teclas, nem com OnChartEvent). La' o campo so' exibe e vale o - / +.
   ObjectSetInteger(0, nome, OBJPROP_READONLY, g_tester);
   ObjectSetInteger(0, nome, OBJPROP_SELECTABLE, false);

   CriaBotao(btMais, "+", x + 68, y, clrDimGray, 22, 20);
}

// So' reescreve o campo quando o texto difere do valor vigente: assim um valor
// digitado valido nao e' tocado, e um campo apagado/invalido volta ao vigente.
// Digitacao: o texto do campo so' e' lido depois de ficar PARADO (1 s se valido,
// 4 s se vazio/invalido). Antes disso o EA nao toca no campo - ler a cada tick
// aplicava numero pela metade e devolvia o valor antigo a um campo apagado.
string g_campo_nome[3] = {SIMX_ED_L, SIMX_ED_S, SIMX_ED_A};
string g_campo_txt[3];            // ultimo texto visto em cada campo
uint   g_campo_ms[3];             // GetTickCount() (relogio real) da ultima mudanca; 0 = escrito pelo EA

void MostraCampo(int i, string texto)
{
   if(ObjectGetString(0, g_campo_nome[i], OBJPROP_TEXT) != texto)
      ObjectSetString(0, g_campo_nome[i], OBJPROP_TEXT, texto);
   g_campo_txt[i] = texto;
   g_campo_ms[i]  = 0;
}

void MostraCampos()
{
   MostraCampo(0, DoubleToString(g_lote, 0));
   MostraCampo(1, TxtStop());
   MostraCampo(2, TxtAlvo());
}

// Campo = DISTANCIA em pontos da entrada (vazio = desligado). Negativa so' com
// posicao aberta: stop -50 = 50 pts alem da entrada (trava lucro); alvo -50 = sai
// antes da entrada (reduz a perda).
string TxtStop() { return !g_stop_on ? "" : DoubleToString(-g_stop, 0); }
string TxtAlvo() { return !g_alvo_on ? "" : DoubleToString(g_alvo, 0); }

// ms que o texto do campo esta' parado; -1 = acabou de mudar (registra no Diario)
int CampoParado(int i)
{
   string t = ObjectGetString(0, g_campo_nome[i], OBJPROP_TEXT);
   if(t != g_campo_txt[i])
   {
      PrintFormat("[SIM] campo %s: '%s' -> '%s'", g_campo_nome[i], g_campo_txt[i], t);
      g_campo_txt[i] = t;
      g_campo_ms[i]  = GetTickCount();
      return -1;
   }
   if(g_campo_ms[i] == 0) return 1000000;
   return (int)(GetTickCount() - g_campo_ms[i]);
}

string Pts(double v) { return MathAbs(v) < 0.5 ? "0" : StringFormat("%+.0f", v); }

// Le o campo: -1 = vazio/invalido (o campo volta ao vigente), 0 = "sem", 1 = numero.
// comSinal diz se foi digitado + ou - na frente.
int LeCampo(string nome, double &v, bool &comSinal)
{
   string s = ObjectGetString(0, nome, OBJPROP_TEXT);
   StringTrimLeft(s);
   StringTrimRight(s);
   StringReplace(s, ",", ".");
   comSinal = false;
   if(s == "sem" || StringLen(s) == 0) return 0;
   double sinal = 1;
   for(int i = 0; i < StringLen(s); i++)
   {
      ushort c = StringGetCharacter(s, i);
      if((c < '0' || c > '9') && c != '.') return -1;
   }
   v = sinal * StringToDouble(s);
   return 1;
}

//+------------------------------------------------------------------+
int Init()
{
   g_tester = (bool)MQLInfoInteger(MQL_TESTER);
   MathSrand(SimSemente > 0 ? SimSemente : (int)(GetTickCount() ^ (uint)TimeLocal()));
   trade.SetExpertMagicNumber(SimMagic);
   trade.SetDeviationInPoints(0);

   CriaBotao(SIMX_BTN_C, "COMPRA", 10,  50, clrSeaGreen);
   CriaBotao(SIMX_BTN_V, "VENDA",  105, 50, clrFireBrick);
   CriaBotao(SIMX_BTN_Z, "ZERAR",  200, 50, clrDimGray);
   CriaCampo(SIMX_ED_L, "lote",      SIMX_LB_L, SIMX_BT_LM, SIMX_BT_LP, 10,  90);
   CriaCampo(SIMX_ED_S, "stop pts", SIMX_LB_S, SIMX_BT_SM, SIMX_BT_SP, 105, 90);
   CriaCampo(SIMX_ED_A, "alvo pts", SIMX_LB_A, SIMX_BT_AM, SIMX_BT_AP, 200, 90);

   g_lote = NormVolume(SimLote);
   g_stop_on = (SimStopPts > 0);
   g_stop    = -MathAbs(SimStopPts);
   g_alvo_on = (SimAlvoPts > 0);
   g_alvo    = MathAbs(SimAlvoPts);
   MostraCampos();
   Roteiro_Carrega();
   ChartRedraw();
   return INIT_SUCCEEDED;
}

void Deinit()
{
   if(g_tester)   // no Testador as setas dos negocios ficam no grafico para revisar o teste
   {
      ObjectsDeleteAll(0, "SIM_BT");
      ObjectsDeleteAll(0, "SIM_ED_");
      ObjectsDeleteAll(0, "SIM_LB_");
      ObjectsDeleteAll(0, "SIM_HL_");
   }
   else ObjectsDeleteAll(0, "SIM_");
   ObjectsDeleteAll(0, "SIM_PN_");
}

//+------------------------------------------------------------------+
bool Clicou(string nome)
{
   if(!ObjectGetInteger(0, nome, OBJPROP_STATE)) return false;
   ObjectSetInteger(0, nome, OBJPROP_STATE, false);
   return true;
}

void LeAjustes()
{
   double passoLote = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   if(passoLote <= 0) passoLote = 1;
   bool mudouLote = false, mudouNiveis = false;
   if(Clicou(SIMX_BT_LM)) { g_lote = NormVolume(g_lote - passoLote); mudouLote = true; }
   if(Clicou(SIMX_BT_LP)) { g_lote = NormVolume(g_lote + passoLote); mudouLote = true; }
   // + aumenta a distancia da entrada (vazio -> PassoPts); - diminui. Sem posicao,
   // chegando a 0 desliga (campo vazio); com posicao aberta passa de zero (stop alem
   // da entrada trava lucro; alvo antes da entrada reduz a perda).
   bool posicionado = MinhaPosicao();
   if(Clicou(SIMX_BT_SP)) { if(g_stop_on) g_stop -= SimPassoPts; else { g_stop = -SimPassoPts; g_stop_on = true; } mudouNiveis = true; }
   if(Clicou(SIMX_BT_SM) && g_stop_on) { g_stop += SimPassoPts; if(!posicionado && g_stop >= -0.5) g_stop_on = false; mudouNiveis = true; }
   if(Clicou(SIMX_BT_AP)) { if(g_alvo_on) g_alvo += SimPassoPts; else { g_alvo = SimPassoPts; g_alvo_on = true; } mudouNiveis = true; }
   if(Clicou(SIMX_BT_AM) && g_alvo_on) { g_alvo -= SimPassoPts; if(!posicionado && g_alvo <= 0.5) g_alvo_on = false; mudouNiveis = true; }
   if(mudouNiveis && posicionado) g_ajuste_manual = true;
   // zerado, distancia 0 ou negativa nao vale (seria alem da proxima entrada): desliga
   if(!posicionado && g_pend == 0 && g_env_acao == 0)
   {
      if(g_stop_on && g_stop >= -0.5) { g_stop_on = false; mudouNiveis = true; }
      if(g_alvo_on && g_alvo <= 0.5)  { g_alvo_on = false; mudouNiveis = true; }
   }

   if(mudouLote || mudouNiveis) MostraCampos();

   // valores digitados (so' fora do Testador): distancia em pontos; vazio desliga.
   // Numero do tamanho de um PRECO (ex. 182900) vira pontos a partir da entrada.
   for(int i = 0; i < 3; i++)
   {
      int parado = CampoParado(i);
      if(parado < 1000 || g_campo_ms[i] == 0) continue;   // digitando, ou texto e' do proprio EA
      double v = 0;
      bool sn = false;
      int r = LeCampo(g_campo_nome[i], v, sn);
      bool ok = false;
      if(i == 0)
      {
         if(r == 1 && v > 0) { ok = true; if(MathAbs(NormVolume(v) - g_lote) > 1e-9) { g_lote = NormVolume(v); mudouLote = true; } }
      }
      else if(r == 0)
      {
         ok = true;
         if(i == 1 && g_stop_on) { g_stop_on = false; mudouNiveis = true; }
         if(i == 2 && g_alvo_on) { g_alvo_on = false; mudouNiveis = true; }
      }
      else if(r == 1)
      {
         double ref = SymbolInfoDouble(_Symbol, SYMBOL_LAST);
         if(ref > 0 && v > ref / 2)                   // digitou um preco
         {
            if(MinhaPosicao())
            {
               double dir = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? 1 : -1);
               v  = (NormPreco(v) - PositionGetDouble(POSITION_PRICE_OPEN)) * dir;
               sn = true;
               ok = true;
            }
            else g_ultimo = "sem posicao aberta: digite stop/alvo em PONTOS (o preco depende da entrada)";
         }
         else { ok = true; if(i == 1) v = -v; }     // distancia: stop fica abaixo da entrada
         bool liga = MathAbs(v) > 0.5;
         if(ok && i == 1 && (g_stop_on != liga || MathAbs(v - g_stop) > 1e-9)) { g_stop = v; g_stop_on = liga; mudouNiveis = true; }
         if(ok && i == 2 && (g_alvo_on != liga || MathAbs(v - g_alvo) > 1e-9)) { g_alvo = v; g_alvo_on = liga; mudouNiveis = true; }
      }
      if(ok || parado >= 4000)                       // valido: formata; invalido parado 4 s: volta ao vigente
         MostraCampo(i, i == 0 ? DoubleToString(g_lote, 0) : (i == 1 ? TxtStop() : TxtAlvo()));
   }

   if(mudouLote || mudouNiveis) ChartRedraw();
   if(mudouNiveis) g_reancorar = true;
}

void LeBotoes(const MqlTick &tk)
{
   int acao = 0;
   if(Clicou(SIMX_BTN_C)) acao = 1;
   if(Clicou(SIMX_BTN_V)) acao = (acao == 0 ? -1 : acao);
   if(Clicou(SIMX_BTN_Z)) acao = (acao == 0 ? 2 : acao);
   if(acao == 0) return;
   ChartRedraw();

   if(g_pend != 0 || g_env_acao != 0)
   {
      g_ultimo = "ordem anterior ainda em transito - clique ignorado";
      return;
   }
   g_pend_atraso  = g_tester ? SorteiaAtraso() : 0;
   g_pend         = acao;
   g_pend_req_msc = tk.time_msc;
   g_pend_exe_msc = tk.time_msc + g_pend_atraso;
   g_pend_ref     = (acao == 1 ? tk.ask : (acao == -1 ? tk.bid : 0));
   if(acao == 2 && MinhaPosicao())   // zerar comprado vende no bid, vendido compra no ask
      g_pend_ref = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? tk.bid : tk.ask);
   if(g_pend_atraso == 0 && LivroValido(tk)) Envia();
}

// Cobra o deslize como saque do saldo do Testador
void CobraDeslize(int ticks, double vol, string oque)
{
   double custo = ticks * SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE) * vol;
   if(g_tester) TesterWithdrawal(custo);
   g_custo_desl += custo;
   g_n_desl++;
   g_ultimo = g_ultimo + StringFormat("  | DESLIZE %d tick(s) = -R$%.2f", ticks, custo);
   PrintFormat("[SIM] %s deslizou %d tick(s): -R$%.2f", oque, ticks, custo);
}

// Ancora stop/alvo no preco medio da posicao. Chamado a cada tick enquanto
// g_reancorar estiver ligado: depois de cada execucao e quando stop/alvo mudam.
void AjustaNiveis()
{
   if(!MinhaPosicao()) return;          // posicao ainda nao existe ou ja' zerou
   g_reancorar = false;
   double pm   = PositionGetDouble(POSITION_PRICE_OPEN);
   bool   comp = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
   double sl = 0, tp = 0;
   if(g_stop_on) sl = NormPreco(comp ? pm + g_stop : pm - g_stop);
   if(g_alvo_on) tp = NormPreco(comp ? pm + g_alvo : pm - g_alvo);
   double meioTick = (TickSize() > 0 ? TickSize() : _Point) / 2;
   if(MathAbs(sl - PositionGetDouble(POSITION_SL)) < meioTick &&
      MathAbs(tp - PositionGetDouble(POSITION_TP)) < meioTick) return;   // nada a mudar
   if(!trade.PositionModify((ulong)PositionGetInteger(POSITION_TICKET), sl, tp))
   {
      string msg = StringFormat("stop %s / alvo %s recusado: %s", DoubleToString(sl, _Digits),
                                DoubleToString(tp, _Digits), trade.ResultRetcodeDescription());
      if(msg != g_ult_modif) { g_ultimo = g_ultimo + "  | " + msg; Print("[SIM] ", msg); }
      g_ult_modif = msg;
      if(g_ajuste_manual)   // ex.: stop alem do preco atual. Os campos voltam ao que vale.
      {
         double dir = comp ? 1 : -1, slv = PositionGetDouble(POSITION_SL), tpv = PositionGetDouble(POSITION_TP);
         g_stop_on = (slv > 0); if(g_stop_on) g_stop = (slv - pm) * dir;
         g_alvo_on = (tpv > 0); if(g_alvo_on) g_alvo = (tpv - pm) * dir;
         MostraCampos();
      }
   }
   else { g_ult_modif = ""; LogPosicao("stop/alvo ajustado"); }
   g_ajuste_manual = false;
}

// Envia a ordem depois do atraso. O preco, o stop/alvo e o deslize sao tratados
// em OnTradeTransaction, quando o negocio de fato acontece.
void Envia()
{
   int acao = g_pend;
   g_pend = 0;
   bool ok;

   if(acao == 2)
   {
      if(!MinhaPosicao()) { g_ultimo = "ZERAR: sem posicao"; return; }
      ok = trade.PositionClose((ulong)PositionGetInteger(POSITION_TICKET));
   }
   else
      ok = (acao == 1 ? trade.Buy(g_lote, _Symbol) : trade.Sell(g_lote, _Symbol));

   if(!ok)
   {
      g_ultimo = NomeAcao(acao) + " recusada: " + trade.ResultRetcodeDescription();
      return;
   }
   g_env_acao   = acao;
   g_env_ref    = g_pend_ref;
   g_env_atraso = g_pend_atraso;
   g_ultimo     = StringFormat(">>> %s enviada, aguardando execucao...", NomeAcao(acao));
}

//+------------------------------------------------------------------+
// Marcas no grafico: seta em cada negocio + linhas de entrada/stop/alvo
void MarcaNegocio(ulong deal, string tag, double preco)
{
   bool     compra = (HistoryDealGetInteger(deal, DEAL_TYPE) == DEAL_TYPE_BUY);
   datetime t      = (datetime)HistoryDealGetInteger(deal, DEAL_TIME);
   color    c      = (tag == "STOP" ? clrRed : (tag == "ALVO" ? clrLime : (compra ? clrDodgerBlue : clrOrangeRed)));
   string   n      = "SIM_MK_" + (string)deal;

   ObjectCreate(0, n, compra ? OBJ_ARROW_BUY : OBJ_ARROW_SELL, 0, t, preco);
   ObjectSetInteger(0, n, OBJPROP_COLOR, c);
   ObjectSetInteger(0, n, OBJPROP_WIDTH, 2);
   ObjectSetInteger(0, n, OBJPROP_SELECTABLE, false);

   ObjectCreate(0, n + "_T", OBJ_TEXT, 0, t, preco);
   ObjectSetString (0, n + "_T", OBJPROP_TEXT, " " + tag + " " + DoubleToString(preco, _Digits));
   ObjectSetInteger(0, n + "_T", OBJPROP_ANCHOR, compra ? ANCHOR_LEFT_UPPER : ANCHOR_LEFT_LOWER);
   ObjectSetInteger(0, n + "_T", OBJPROP_COLOR, c);
   ObjectSetInteger(0, n + "_T", OBJPROP_FONTSIZE, 8);
   ObjectSetInteger(0, n + "_T", OBJPROP_SELECTABLE, false);
}

void Linha(string nome, double preco, color c, ENUM_LINE_STYLE estilo, string rotulo, datetime agora,
           bool arrastavel = false)
{
   if(preco <= 0) { ObjectDelete(0, nome); ObjectDelete(0, nome + "_T"); return; }
   if(ObjectFind(0, nome) < 0)
   {
      ObjectCreate(0, nome, OBJ_HLINE, 0, 0, preco);
      ObjectSetInteger(0, nome, OBJPROP_COLOR, c);
      ObjectSetInteger(0, nome, OBJPROP_STYLE, estilo);
      ObjectSetInteger(0, nome, OBJPROP_WIDTH, arrastavel ? 2 : 1);
      ObjectSetInteger(0, nome, OBJPROP_SELECTABLE, arrastavel);
      ObjectSetInteger(0, nome, OBJPROP_SELECTED, arrastavel);   // ja' selecionada: arrasta sem duplo clique
      ObjectSetInteger(0, nome, OBJPROP_BACK, false);
      ObjectCreate(0, nome + "_T", OBJ_TEXT, 0, agora, preco);
      ObjectSetInteger(0, nome + "_T", OBJPROP_ANCHOR, ANCHOR_RIGHT_LOWER);
      ObjectSetInteger(0, nome + "_T", OBJPROP_COLOR, c);
      ObjectSetInteger(0, nome + "_T", OBJPROP_FONTSIZE, 8);
      ObjectSetInteger(0, nome + "_T", OBJPROP_SELECTABLE, false);
   }
   ObjectSetDouble (0, nome, OBJPROP_PRICE, preco);
   ObjectMove      (0, nome + "_T", 0, agora, preco);   // rotulo acompanha a ultima barra
   ObjectSetString (0, nome + "_T", OBJPROP_TEXT, rotulo);
}

// Linha de stop/alvo arrastada com o mouse: o preco da linha difere do que o EA
// desenhou por ultimo. Vira o novo resultado em pontos e reposiciona a ordem.
double g_desenho_sl = 0, g_desenho_tp = 0;

bool LeArrasto(string nome, double &desenhado, double pm, double dir, double &alvoPts, bool &ligado)
{
   if(ObjectFind(0, nome) < 0 || desenhado <= 0) return false;
   double p = NormPreco(ObjectGetDouble(0, nome, OBJPROP_PRICE));
   double meioTick = (TickSize() > 0 ? TickSize() : _Point) / 2;
   if(MathAbs(p - desenhado) < meioTick) return false;
   alvoPts  = (p - pm) * dir;
   ligado   = true;
   desenhado = p;
   PrintFormat("[SIM] %s arrastado para %s (%s pts)", nome == "SIM_HL_STOP" ? "STOP" : "ALVO",
               DoubleToString(p, _Digits), Pts(alvoPts));
   return true;
}

// Rotulos em pontos de RESULTADO a partir da entrada: STOP -300 / +50, ALVO +200 / -50
void DesenhaNiveis(const MqlTick &tk)
{
   double pm = 0, sl = 0, tp = 0;
   string rEnt = "", rStop = "", rAlvo = "";
   if(MinhaPosicao())
   {
      bool   comp = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      double dir  = comp ? 1 : -1;
      pm = PositionGetDouble(POSITION_PRICE_OPEN);
      bool arrastou = LeArrasto("SIM_HL_STOP", g_desenho_sl, pm, dir, g_stop, g_stop_on);
      arrastou = LeArrasto("SIM_HL_ALVO", g_desenho_tp, pm, dir, g_alvo, g_alvo_on) || arrastou;
      if(arrastou)
      {
         MostraCampos();
         AjustaNiveis();          // manda o novo stop/alvo agora
      }
      sl = PositionGetDouble(POSITION_SL);
      tp = PositionGetDouble(POSITION_TP);
      if(arrastou && MinhaPosicao())
      {
         sl = PositionGetDouble(POSITION_SL);   // recusado pela corretora: a linha volta ao nivel vigente
         tp = PositionGetDouble(POSITION_TP);
         g_stop_on = (sl > 0);
         if(g_stop_on) g_stop = (sl - pm) * dir;
         g_alvo_on = (tp > 0);
         if(g_alvo_on) g_alvo = (tp - pm) * dir;
         MostraCampos();
      }
      double saida = comp ? tk.bid : tk.ask;   // preco em que zeraria agora
      rEnt  = StringFormat("ENTRADA %s   agora %s", DoubleToString(pm, _Digits),
                           saida > 0 ? Pts((saida - pm) * dir) : "-");
      rStop = StringFormat("STOP %s pts   (%s)", Pts((sl - pm) * dir), DoubleToString(sl, _Digits));
      rAlvo = StringFormat("ALVO %s pts   (%s)", Pts((tp - pm) * dir), DoubleToString(tp, _Digits));
   }
   Linha("SIM_HL_ENTRADA", pm, clrSilver,    STYLE_DASH,  rEnt,  tk.time);
   Linha("SIM_HL_STOP",    sl, clrRed,       STYLE_SOLID, rStop, tk.time, true);
   Linha("SIM_HL_ALVO",    tp, clrLime,      STYLE_SOLID, rAlvo, tk.time, true);
   g_desenho_sl = sl;
   g_desenho_tp = tp;
}

//+------------------------------------------------------------------+
void Negocio(const MqlTradeTransaction &t,
                        const MqlTradeRequest &req,
                        const MqlTradeResult &res)
{
   if(t.type != TRADE_TRANSACTION_DEAL_ADD) return;
   if(!HistoryDealSelect(t.deal)) return;
   if(HistoryDealGetString(t.deal, DEAL_SYMBOL) != _Symbol) return;
   if((ulong)HistoryDealGetInteger(t.deal, DEAL_MAGIC) != SimMagic) return;   // negocio do EA hospedeiro: nao e' do simulador

   long   motivo = HistoryDealGetInteger(t.deal, DEAL_REASON);
   double vol    = HistoryDealGetDouble(t.deal, DEAL_VOLUME);
   double preco  = HistoryDealGetDouble(t.deal, DEAL_PRICE);
   string tag;
   double prob;

   if(motivo == DEAL_REASON_SL)      { tag = "STOP"; prob = SimProbDeslizeStop; }
   else if(motivo == DEAL_REASON_TP) { tag = "ALVO"; prob = SimProbDeslizeAlvo; }
   else if(g_env_acao != 0 && (ulong)HistoryDealGetInteger(t.deal, DEAL_MAGIC) == SimMagic)
   {
      int acao = g_env_acao;
      g_env_acao = 0;
      tag  = NomeAcao(acao);
      prob = SimProbDeslizeMercado;
      g_n_exec++;
      string mov = "";
      if(g_env_ref > 0)
      {
         bool compra = (HistoryDealGetInteger(t.deal, DEAL_TYPE) == DEAL_TYPE_BUY);
         double d = (compra ? preco - g_env_ref : g_env_ref - preco);  // >0 = pior
         mov = StringFormat(", tela %s, atraso custou %+.0f pts", DoubleToString(g_env_ref, _Digits), -d);
      }
      g_ultimo = StringFormat("%s %.0f @ %s (atraso %d ms%s)", tag, vol,
                              DoubleToString(preco, _Digits), g_env_atraso, mov);
      MarcaNegocio(t.deal, tag, preco);
      Print("[SIM] ", g_ultimo);
      if(acao != 2) g_reancorar = true;
      if(g_tester)
      {
         int desl = SorteiaDeslize(prob);
         if(desl > 0) CobraDeslize(desl, vol, tag);
      }
      return;
   }
   else return;

   g_n_exec++;
   g_ultimo = StringFormat("%s executado %.0f @ %s", tag, vol, DoubleToString(preco, _Digits));

   // O Testador dispara stop/alvo pelo ULTIMO negocio mas executa pelo bid/ask, e nos
   // ticks historicos da B3 o livro fica defasado em movimento rapido (medido WINV26
   // 01/09 11:00:04: ultimo varreu 182280->182245 com o ask parado em 182375; alvo de
   // venda em 182260 saiu a 182375). Preco justo = o nivel; no stop, o ultimo se o
   // mercado pulou alem dele. So' corrige quando o Testador foi PIOR que o justo.
   double nivel = (motivo == DEAL_REASON_SL ? g_pos_sl : g_pos_tp);
   if(g_tester && nivel > 0)
   {
      bool fechaComprado = (HistoryDealGetInteger(t.deal, DEAL_TYPE) == DEAL_TYPE_SELL);
      double justo = nivel;
      MqlTick k;
      if(motivo == DEAL_REASON_SL && SymbolInfoTick(_Symbol, k) && k.last > 0)
         justo = fechaComprado ? MathMin(nivel, k.last) : MathMax(nivel, k.last);
      double pts = fechaComprado ? justo - preco : preco - justo;   // >0 = Testador pior
      double tkSize = TickSize();
      if(pts > 0 && tkSize > 0)
      {
         double rs = pts / tkSize * SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE) * vol;
         TesterDeposit(rs);
         g_ultimo += StringFormat("  | livro defasado: corrigido p/ %s (+R$%.2f)", DoubleToString(justo, _Digits), rs);
         PrintFormat("[SIM] %s: Testador executou a %s com livro defasado; preco justo %s, devolvido +R$%.2f",
                     tag, DoubleToString(preco, _Digits), DoubleToString(justo, _Digits), rs);
         preco = justo;
      }
   }
   MarcaNegocio(t.deal, tag, preco);
   Print("[SIM] ", g_ultimo);
   if(g_tester)
   {
      int desl = SorteiaDeslize(prob);
      if(desl > 0) CobraDeslize(desl, vol, tag);
   }
}

//+------------------------------------------------------------------+
// Roteiro: cliques automaticos para testar o EA sem visualizacao.
// Formato "HH:MM ACAO,HH:MM ACAO", ACAO = COMPRA | VENDA | ZERAR | STOP=n | ALVO=n.
// Cada passo roda uma vez por dia, pelo mesmo caminho do clique na tela.
string   g_rot_hora[];
string   g_rot_acao[];
int      g_rot_dia = -1;
bool     g_rot_feito[];

void Roteiro_Carrega()
{
   string passos[];
   int n = StringSplit(SimRoteiro, ',', passos);
   ArrayResize(g_rot_hora, 0);
   ArrayResize(g_rot_acao, 0);
   for(int i = 0; i < n; i++)
   {
      string p = passos[i];
      StringTrimLeft(p);
      StringTrimRight(p);
      int sp = StringFind(p, " ");
      if(sp < 0) continue;
      int k = ArraySize(g_rot_hora);
      ArrayResize(g_rot_hora, k + 1);
      ArrayResize(g_rot_acao, k + 1);
      g_rot_hora[k] = StringSubstr(p, 0, sp);
      g_rot_acao[k] = StringSubstr(p, sp + 1);
   }
   ArrayResize(g_rot_feito, ArraySize(g_rot_hora));
}

// Digita no campo como se ja' estivesse parado ha' tempo (o teste sem visual roda
// mais rapido que o relogio real)
void Roteiro_Digita(int i, string texto)
{
   ObjectSetString(0, g_campo_nome[i], OBJPROP_TEXT, texto);
   g_campo_txt[i] = texto;
   g_campo_ms[i]  = GetTickCount() - 5000;
}

void Roteiro_Executa(const MqlTick &tk)
{
   if(ArraySize(g_rot_hora) == 0) return;
   MqlDateTime d;
   TimeToStruct(tk.time, d);
   if(d.day_of_year != g_rot_dia) { g_rot_dia = d.day_of_year; ArrayInitialize(g_rot_feito, false); }
   string agora = StringFormat("%02d:%02d", d.hour, d.min);
   for(int i = 0; i < ArraySize(g_rot_hora); i++)
   {
      if(g_rot_feito[i] || agora < g_rot_hora[i]) continue;
      g_rot_feito[i] = true;
      string a = g_rot_acao[i];
      PrintFormat("[ROTEIRO] %s %s (bid %s ask %s)", agora, a,
                  DoubleToString(tk.bid, _Digits), DoubleToString(tk.ask, _Digits));
      if(a == "COMPRA")      ObjectSetInteger(0, SIMX_BTN_C, OBJPROP_STATE, true);
      else if(a == "VENDA")  ObjectSetInteger(0, SIMX_BTN_V, OBJPROP_STATE, true);
      else if(a == "ZERAR")  ObjectSetInteger(0, SIMX_BTN_Z, OBJPROP_STATE, true);
      else if(StringFind(a, "STOP=") == 0) Roteiro_Digita(1, StringSubstr(a, 5));
      else if(StringFind(a, "ALVO=") == 0) Roteiro_Digita(2, StringSubstr(a, 5));
      // MOVE_STOP=+50 / MOVE_ALVO=-30: move a linha como o mouse faria (pontos de resultado)
      else if((StringFind(a, "MOVE_STOP=") == 0 || StringFind(a, "MOVE_ALVO=") == 0) && MinhaPosicao())
      {
         double dir = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? 1 : -1);
         double p   = PositionGetDouble(POSITION_PRICE_OPEN) + dir * StringToDouble(StringSubstr(a, 10));
         ObjectSetDouble(0, StringFind(a, "MOVE_STOP=") == 0 ? "SIM_HL_STOP" : "SIM_HL_ALVO", OBJPROP_PRICE, p);
      }
   }
}

void LogPosicao(string quando)
{
   if(!MinhaPosicao()) { PrintFormat("[SIM] %s: ZERADO", quando); return; }
   PrintFormat("[SIM] %s: %s %.0f @ %s stop %s alvo %s", quando,
               PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? "COMPRADO" : "VENDIDO",
               PositionGetDouble(POSITION_VOLUME),
               DoubleToString(PositionGetDouble(POSITION_PRICE_OPEN), _Digits),
               DoubleToString(PositionGetDouble(POSITION_SL), _Digits),
               DoubleToString(PositionGetDouble(POSITION_TP), _Digits));
}

//+------------------------------------------------------------------+
void EscrevePainel(string txt)
{
   string linha[];
   int n = StringSplit(txt, '\n', linha);
   for(int i = 0; i < 8; i++)
   {
      string nome = "SIM_PN_" + (string)i;
      string s = (i < n ? linha[i] : "");
      if(StringLen(s) == 0) { if(ObjectFind(0, nome) >= 0) ObjectDelete(0, nome); continue; }
      if(ObjectFind(0, nome) < 0)
      {
         ObjectCreate(0, nome, OBJ_LABEL, 0, 0, 0);
         ObjectSetInteger(0, nome, OBJPROP_CORNER, CORNER_RIGHT_UPPER);
         ObjectSetInteger(0, nome, OBJPROP_ANCHOR, ANCHOR_RIGHT_UPPER);
         ObjectSetInteger(0, nome, OBJPROP_XDISTANCE, 10);
         ObjectSetInteger(0, nome, OBJPROP_YDISTANCE, 10 + i * 16);
         ObjectSetInteger(0, nome, OBJPROP_FONTSIZE, 9);
         ObjectSetInteger(0, nome, OBJPROP_COLOR, clrSilver);
         ObjectSetInteger(0, nome, OBJPROP_SELECTABLE, false);
      }
      ObjectSetString(0, nome, OBJPROP_TEXT, s);
   }
}

void Painel(const MqlTick &tk)
{
   string pos = "ZERADO";
   double flut = 0;
   if(MinhaPosicao())
   {
      bool comp = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      flut = PositionGetDouble(POSITION_PROFIT);
      g_pos_sl = PositionGetDouble(POSITION_SL);   // guardados para corrigir a execucao do stop/alvo
      g_pos_tp = PositionGetDouble(POSITION_TP);
      pos = StringFormat("%s %.0f @ %s   stop %s   alvo %s",
                         comp ? "COMPRADO" : "VENDIDO",
                         PositionGetDouble(POSITION_VOLUME),
                         DoubleToString(PositionGetDouble(POSITION_PRICE_OPEN), _Digits),
                         DoubleToString(PositionGetDouble(POSITION_SL), _Digits),
                         DoubleToString(PositionGetDouble(POSITION_TP), _Digits));
   }
   string txt = "";
   if(pos != "ZERADO") txt += StringFormat("%s   R$ %.2f\n", pos, flut);
   if(g_pend != 0) txt += StringFormat("enviando %s  %d ms\n", NomeAcao(g_pend), (int)(tk.time_msc - g_pend_req_msc));
   if(g_n_desl > 0) txt += StringFormat("deslizes %d  -R$ %.2f\n", g_n_desl, g_custo_desl);
   if(StringLen(g_ultimo) > 0) txt += g_ultimo + "\n";
   if(!LivroValido(tk) && tk.last > 0) txt += "sem compra/venda no livro: teste no contrato, nao no WIN$N\n";
   EscrevePainel(txt);
}

void Tick()
{
   MqlTick tk;
   if(!SymbolInfoTick(_Symbol, tk)) return;
   Roteiro_Executa(tk);
   LeAjustes();
   LeBotoes(tk);
   if(g_pend != 0 && tk.time_msc >= g_pend_exe_msc)
   {
      if(tk.time_msc - g_pend_exe_msc > 60000)
      {
         // o clique ficou sem mercado (fim de pregao, leilao): no pregao real a
         // ordem nao atravessaria a noite esperando
         g_ultimo = NomeAcao(g_pend) + StringFormat(" cancelada: 60 s sem compra/venda no livro (bid %s / ask %s / ultimo %s)",
                    DoubleToString(tk.bid, _Digits), DoubleToString(tk.ask, _Digits), DoubleToString(tk.last, _Digits));
         Print("[SIM] ", g_ultimo);
         g_pend   = 0;
      }
      else if(LivroValido(tk)) Envia();
      // senao: espera o proximo tick com compra e venda no livro
   }
   if(g_reancorar) AjustaNiveis();
   DesenhaNiveis(tk);
   Painel(tk);
}
//+------------------------------------------------------------------+
}

#!/usr/bin/env python3
"""Backtest Engine v2.0 - 30 dias com otimização automática"""

import ccxt
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import json, time

class BacktestEngine:
    def __init__(self):
        self.exchange = ccxt.bitget({'enableRateLimit': True})
        self.symbols = ['BTC/USDT:USDT','ETH/USDT:USDT','SOL/USDT:USDT','BNB/USDT:USDT','AVAX/USDT:USDT']
    
    def fetch_data(self, days=30):
        print(f"📥 Baixando {days} dias...")
        since = int((datetime.now() - timedelta(days=days)).timestamp() * 1000)
        data = {}
        for sym in self.symbols:
            print(f"  {sym.split('/')[0]}...", end=' ')
            d = {}
            for tf, lim in [('1h', 800), ('15m', 2000)]:
                try:
                    ohlcv = self.exchange.fetch_ohlcv(sym, tf, since=since, limit=lim)
                    if ohlcv:
                        df = pd.DataFrame(ohlcv, columns=['ts','open','high','low','close','volume'])
                        df['ts'] = pd.to_datetime(df['ts'], unit='ms')
                        df.set_index('ts', inplace=True)
                        d[tf] = df
                except: pass
                time.sleep(0.15)
            if d: data[sym] = d; print("✅")
            else: print("❌")
            time.sleep(0.25)
        return data
    
    def calc_all(self, df):
        df = df.copy()
        df['ema9']  = df['close'].ewm(span=9,  adjust=False).mean()
        df['ema21'] = df['close'].ewm(span=21, adjust=False).mean()
        df['ema50'] = df['close'].ewm(span=50, adjust=False).mean()
        df['ema200']= df['close'].ewm(span=200,adjust=False).mean()
        delta = df['close'].diff()
        g = delta.where(delta > 0, 0).rolling(14).mean()
        l = (-delta.where(delta < 0, 0)).rolling(14).mean()
        df['rsi'] = 100 - (100 / (1 + g/l))
        tr1 = df['high'] - df['low']
        tr2 = abs(df['high'] - df['close'].shift())
        tr3 = abs(df['low'] - df['close'].shift())
        df['atr'] = pd.concat([tr1,tr2,tr3], axis=1).max(axis=1).rolling(14).mean()
        df['vol_ma'] = df['volume'].rolling(20).mean()
        return df
    
    def run(self, days=30, rsi_os=35, rsi_ob=65, vol_mult=1.5):
        data = self.fetch_data(days)
        print(f"\n🚀 Backtest (RSI_os={rsi_os}, RSI_ob={rsi_ob}, vol={vol_mult}x)...")
        
        equity = 10000.0
        initial = equity
        trades = []
        
        # Unificar timeline M15
        all_ts = set()
        for d in data.values():
            if '15m' in d: all_ts.update(d['15m'].index)
        timeline = sorted(all_ts)
        
        open_pos = {}
        
        for ts in timeline:
            # Fechar posições
            for sym in list(open_pos.keys()):
                if '15m' not in data.get(sym, {}): continue
                df = data[sym]['15m']
                future = df[df.index > ts]
                if len(future) == 0: continue
                sig = open_pos[sym]
                size = (equity * 0.01 * sig.get('lev', 5)) / sig['entry']
                
                for _, c in future.iterrows():
                    if (sig['side']=='long' and c['low'] <= sig['sl']) or (sig['side']=='short' and c['high'] >= sig['sl']):
                        pnl = (sig['sl']-sig['entry'])*size if sig['side']=='long' else (sig['entry']-sig['sl'])*size
                        trades.append({'pnl': pnl, 'reason': 'SL'}); equity += pnl; del open_pos[sym]; break
                    if (sig['side']=='long' and c['high'] >= sig['tp2']) or (sig['side']=='short' and c['low'] <= sig['tp2']):
                        pnl = (sig['tp2']-sig['entry'])*size if sig['side']=='long' else (sig['entry']-sig['tp2'])*size
                        trades.append({'pnl': pnl, 'reason': 'TP2'}); equity += pnl; del open_pos[sym]; break
            
            # Novos sinais
            if len(open_pos) >= 3: continue
            
            for sym, d in data.items():
                if sym in open_pos or '15m' not in d or '1h' not in d: continue
                
                df15 = self.calc_all(d['15m'][d['15m'].index <= ts])
                df1h = self.calc_all(d['1h'][d['1h'].index <= ts])
                
                if len(df15) < 60 or len(df1h) < 50: continue
                last15 = df15.iloc[-1]
                last1h = df1h.iloc[-1]
                
                price = float(last15['close'])
                rsi_h1 = float(last1h['rsi'])
                atr_h1 = float(last1h['atr'])
                ema9_m15 = float(last15['ema9'])
                ema21_m15 = float(last15['ema21'])
                vol = float(last15['volume'])
                vol_ma = float(last15['vol_ma'])
                
                if any(pd.isna([rsi_h1, atr_h1, ema9_m15, ema21_m15])): continue
                
                # LONG: RSI_H1 < os + EMA cross + volume
                if rsi_h1 < rsi_os and ema9_m15 > ema21_m15 and vol > vol_mult * vol_ma:
                    sl = price - atr_h1 * 1.5
                    tp1 = price * 1.015
                    tp2 = price * 1.030
                    lev = min(20, max(5, int(100 / (atr_h1/price*100*1.5))))
                    open_pos[sym] = {'side':'long','entry':price,'sl':sl,'tp1':tp1,'tp2':tp2,'lev':lev}
                
                # SHORT: RSI_H1 > ob + EMA cross
                elif rsi_h1 > rsi_ob and ema9_m15 < ema21_m15 and vol > vol_mult * vol_ma:
                    sl = price + atr_h1 * 1.5
                    tp1 = price * 0.985
                    tp2 = price * 0.970
                    lev = min(20, max(5, int(100 / (atr_h1/price*100*1.5))))
                    open_pos[sym] = {'side':'short','entry':price,'sl':sl,'tp1':tp1,'tp2':tp2,'lev':lev}
        
        # Métricas
        wins = [t for t in trades if t['pnl'] > 0]
        ret = (equity - initial) / initial * 100
        wr = len(wins)/len(trades)*100 if trades else 0
        pf = sum(t['pnl'] for t in wins) / abs(sum(t['pnl'] for t in trades if t['pnl'] <= 0)) if any(t['pnl'] <= 0 for t in trades) else 0
        
        return {
            'days': days, 'trades': len(trades), 'win_rate': wr,
            'profit_factor': pf, 'total_return': ret,
            'final_equity': equity, 'params': {'rsi_os': rsi_os, 'rsi_ob': rsi_ob, 'vol_mult': vol_mult}
        }
    
    def optimize(self, days=30):
        """Otimiza parâmetros automaticamente"""
        print("\n🔬 Otimizando parâmetros...")
        best = None
        best_score = 0
        
        for rsi_os in [30, 35, 40]:
            for rsi_ob in [60, 65, 70]:
                for vol in [1.2, 1.5, 2.0]:
                    result = self.run(days, rsi_os, rsi_ob, vol)
                    # Score: win_rate * profit_factor
                    score = result['win_rate'] * result['profit_factor']
                    if score > best_score:
                        best_score = score
                        best = result
                    print(f"  RSI {rsi_os}/{rsi_ob} vol {vol}x | Win: {result['win_rate']:.0f}% | PF: {result['profit_factor']:.2f}")
        
        print(f"\n🏆 MELHORES PARAMS: {best['params']}")
        print(f"   Win Rate: {best['win_rate']:.1f}% | PF: {best['profit_factor']:.2f} | Return: {best['total_return']:+.2f}%")
        return best

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--days', type=int, default=30)
    parser.add_argument('--optimize', action='store_true')
    args = parser.parse_args()
    
    bt = BacktestEngine()
    if args.optimize:
        result = bt.optimize(args.days)
    else:
        result = bt.run(args.days)
    
    print(json.dumps(result, indent=2))

import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const read=name=>readFileSync(new URL('../src/'+name,import.meta.url),'utf8');

test('additive funding has separate explicit action in simulation and live',()=>{
  const form=read('BudgetTopup.jsx');
  assert.match(form,/Number\(budget\)\+Number\(extra\|\|0\)/);
  assert.match(form,/additional_usd:extra,expected_budget_usd:Number\(budget\)/);
  assert.match(form,/Neues Gesamtbudget/);
  assert.match(read('ExtraCoinPaperControl.jsx'),/paperTopup\(/);
  assert.match(read('UserPaperSessions.jsx'),/paperTopup\(/);
  const live=read('LiveBudgetTopup.jsx');
  assert.match(live,/additional_usd:extra,expected_budget_usd:String\(budget\),expected_revision:revision/);
  assert.match(live,/await authorizeCentralEvmWalletCoin/);
  assert.match(live,/result.revision!==state.target_revision/);
  assert.doesNotMatch(live,/auto-session.*start/);
});
test('live additive control is connected to the selected wallet coin',()=>{
  assert.match(read('TradingSetupPreview.jsx'),/!paperAvailable&&renderLiveBudget\?\.\(opened\)/);
  assert.match(read('PrivyWalletPanel.jsx'),/renderLiveBudget=\{coin=><LiveBudgetTopup/);
});

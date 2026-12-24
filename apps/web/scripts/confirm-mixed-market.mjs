import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {readFileSync,writeFileSync} from 'node:fs';
import {hash} from 'node:crypto';
import {mixedInput,screenMixed,confirmMixed} from './mixed-market.mjs';

const root=new URL('../../../standalone/',import.meta.url);
const fixture=file=>new URL('retail-formulas/tests/'+file+'.json',root);
const market=JSON.parse(readFileSync(fixture('mixed_lots')));
const execute=promisify(execFile);
const [binary,profiles,...names]=process.argv.slice(2);
for(const name of names){
  if(!['fury','arms','frost'].includes(name)) throw new Error('unknown_fixture');
  const raw=readFileSync(fixture('mixed_'+name));
  const data=JSON.parse(raw);
  const input=mixedInput(market,data);
  const screened=await screenMixed(input,12);
  const {finalists,pages}=screened;
  const started=performance.now();
  const {stage,...result}=await confirmMixed(input,screened,async(i,n,signal)=>{
    const {stdout}=await execute('python3',['-m','retail_search.mixed_score',binary,profiles,name,String(i),String(n)],{cwd:root,signal});
    return JSON.parse(stdout);
  });
  const confirmationMs=performance.now()-started;
  const report={sourceSha256:hash('sha256',raw,'hex'),finalists,pages,...result,confirmationMs};
  writeFileSync(fixture('mixed_'+name+'_confirm'),JSON.stringify(report,null,2)+'\n');
  console.log(name,confirmationMs,result.purchases,result.reasons);
}

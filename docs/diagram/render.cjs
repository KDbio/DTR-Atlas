const {instance}=require('@viz-js/viz')
const fs=require('fs'), path=require('path')
const dir=path.resolve(__dirname,'../database');
(async()=>{
 for (const name of fs.readdirSync(dir).filter(x=>x.endsWith('.dot'))){
  console.log(name);const viz=await instance(); const svg=viz.renderString(fs.readFileSync(path.join(dir,name),'utf8'),{format:'svg'})
  fs.writeFileSync(path.join(dir,name.replace('.dot','.svg')),svg)
 }
})().catch(e=>{console.error(e);process.exitCode=1})

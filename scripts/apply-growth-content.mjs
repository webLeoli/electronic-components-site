import 'dotenv/config';
import { PrismaClient } from '@prisma/client';
import fs from 'node:fs';
const [mode, input] = process.argv.slice(2);
if (!['check','apply','rollback'].includes(mode) || !input) throw Error('Usage: check|apply|rollback patch.json');
const patches=JSON.parse(fs.readFileSync(input,'utf8'));
const expected=new Set(['eol-nrnd-obsolete-ic-lifecycle-explained','artix-7-vs-spartan-7-vs-kintex-7','fpga-speed-grades-explained','idea-std-1010-counterfeit-detection-guide']);
if(patches.length!==4 || new Set(patches.map(p=>p.slug)).size!==4 || patches.some(p=>!expected.has(p.slug))) throw Error('Unexpected article scope');
const db=new PrismaClient();
try {
  await db.$transaction(async tx=>{
    for(const patch of patches) {
      const from=mode==='rollback'?patch.after:patch.before;
      const to=mode==='rollback'?patch.before:patch.after;
      const where={slug:patch.slug,...from};
      if(await tx.blogPost.count({where})!==1) throw Error('Content changed since snapshot: '+patch.slug);
      if(mode!=='check') {
        const result=await tx.blogPost.updateMany({where,data:to});
        if(result.count!==1) throw Error('Concurrent content change: '+patch.slug);
      }
    }
  });
  console.log(JSON.stringify({mode,count:patches.length,slugs:patches.map(p=>p.slug)}));
} finally {await db.$disconnect();}

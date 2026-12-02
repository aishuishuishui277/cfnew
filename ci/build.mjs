import { readFile, writeFile, readdir, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { transform } from '../src/transform.mjs';
const target = process.argv[2];
if (!target || process.version.slice(1) !== (await readFile('.node-version','utf8')).trim()) throw new Error('Exact Node version and staging directory required');
const config = JSON.parse(await readFile('release.json','utf8'));
async function compile(relative = '') {
  for (const entry of (await readdir(path.join('example',relative),{withFileTypes:true})).sort((a,b)=>a.name < b.name ? -1 : 1)) {
    const name = path.join(relative,entry.name);
    if (entry.isDirectory()) { await compile(name); continue; }
    if (!entry.isFile() || !/\.m?js$/.test(name)) throw new Error('Only ESM .js/.mjs source supported: ' + name);
    const result = await transform(await readFile(path.join('example',name),'utf8'),config.profile);
    await mkdir(path.join(target,path.dirname(name)),{recursive:true});
    await writeFile(path.join(target,name),result,{flag:'wx'});
  }
}
await compile();

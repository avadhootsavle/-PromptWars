const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(require('node:path').join(__dirname,'../dist/app.js'),'utf8');
const status=vm.runInNewContext('('+source.slice(source.indexOf('function status('),source.indexOf('\nfunction toast('))+')');
const day=n=>{const d=new Date();d.setDate(d.getDate()+n);return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
for(const [qty,daily,expiry,expected] of [[10,2,-1,'Expired'],[0,2,10,'Out of stock'],[10,2,0,'Near expiry'],[10,2,3,'Near expiry'],[1,2,10,'Low stock'],[50,1,40,'Overstock'],[10,0,40,'Overstock'],[10,2,10,'Healthy']]) assert.equal(status({qty,daily,expiry:day(expiry)})[0],expected);
console.log('Passed: eight stock-alert boundary cases.');

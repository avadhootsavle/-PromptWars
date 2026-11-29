const COLUMNS=['name','qty','price','cost','daily','expiry'];

export function parseInventoryCsv(text){
 if(typeof text!=='string'||text.length>1000000)throw new Error('CSV file must be 1 MB or smaller.');
 const source=text.replace(/^\uFEFF/,'');
 const rows=[];let row=[],field='',quoted=false,closed=false;
 for(let i=0;i<source.length;i++){
  const ch=source[i];
  if(quoted){
   if(ch==='"'&&source[i+1]==='"'){field+='"';i++}
   else if(ch==='"'){quoted=false;closed=true}
   else field+=ch;
   continue;
  }
  if(closed&&ch!==','&&ch!=='\r'&&ch!=='\n')throw new Error('Unexpected text after a quoted CSV value.');
  if(ch==='"'){
   if(field!=='')throw new Error('Unexpected quote in CSV value.');
   quoted=true;continue;
  }
  if(ch===','){row.push(field);field='';closed=false;continue}
  if(ch==='\r'||ch==='\n'){
   if(ch==='\r'&&source[i+1]==='\n')i++;
   row.push(field);rows.push(row);row=[];field='';closed=false;continue;
  }
  field+=ch;
 }
 if(quoted)throw new Error('CSV has an unclosed quoted value.');
 if(field!==''||row.length){row.push(field);rows.push(row)}
 const nonblank=rows.filter(r=>r.some(cell=>cell.trim()!==''));
 if(!nonblank.length)throw new Error('CSV file is empty.');
 const header=nonblank.shift().map(x=>x.trim().toLowerCase());
 if(header.length!==COLUMNS.length||header.some((x,i)=>x!==COLUMNS[i]))throw new Error('CSV columns must be: name, qty, price, cost, daily, expiry.');
 if(!nonblank.length)throw new Error('CSV has no product rows.');
 if(nonblank.length>500)throw new Error('Import up to 500 products at a time.');
 const names=new Set();
 return nonblank.map((cells,index)=>{
  if(cells.length!==COLUMNS.length)throw new Error(`Row ${index+2} must have six columns.`);
  const [rawName,rawQty,rawPrice,rawCost,rawDaily,rawExpiry]=cells.map(x=>x.trim());
  const name=rawName;
  if(!name||name.length>80)throw new Error(`Row ${index+2} needs a product name of 1 to 80 characters.`);
  const key=name.toLocaleLowerCase();
  if(names.has(key))throw new Error(`“${name}” appears more than once in the CSV.`);
  names.add(key);
  const qty=Number(rawQty),price=Number(rawPrice),cost=Number(rawCost),daily=Number(rawDaily);
  if(!Number.isInteger(qty)||qty<0||qty>1e9)throw new Error(`Row ${index+2} has an invalid stock quantity.`);
  if(!Number.isFinite(price)||price<=0||price>1e9||!Number.isFinite(cost)||cost<0||cost>1e9||!Number.isFinite(daily)||daily<0||daily>1e9)throw new Error(`Row ${index+2} has an invalid price, cost, or daily sales value.`);
  const match=/^(\d{4})-(\d{2})-(\d{2})$/.exec(rawExpiry);
  if(!match){throw new Error(`Row ${index+2} needs an expiry date in YYYY-MM-DD format.`)}
  const date=new Date(Date.UTC(+match[1],+match[2]-1,+match[3]));
  if(date.getUTCFullYear()!==+match[1]||date.getUTCMonth()+1!==+match[2]||date.getUTCDate()!==+match[3])throw new Error(`Row ${index+2} has an invalid expiry date.`);
  return {name,qty,price,cost,daily,expiry:rawExpiry};
 });
}

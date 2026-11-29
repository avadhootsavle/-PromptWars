import assert from 'node:assert/strict';
import {parseInventoryCsv} from '../dist/csv-import.mjs';

const parsed=parseInventoryCsv('\uFEFFname,qty,price,cost,daily,expiry\r\n"Rice, sona masoori 5 kg",12,355,312,1.6,2027-12-31\r\n"Tea ""Premium"" 500 g",8,278,244,0,2027-11-30\r\n');
assert.equal(parsed.length,2);
assert.equal(parsed[0].name,'Rice, sona masoori 5 kg');
assert.equal(parsed[0].qty,12);
assert.equal(parsed[1].name,'Tea "Premium" 500 g');
for(const bad of [
 'product,qty,price,cost,daily,expiry\nRice,1,10,9,1,2027-01-01',
 'name,qty,price,cost,daily,expiry\nRice,-1,10,9,1,2027-01-01',
 'name,qty,price,cost,daily,expiry\nRice,1,10,9,1,2027-02-30',
 'name,qty,price,cost,daily,expiry\n"Rice,1,10,9,1,2027-01-01',
 'name,qty,price,cost,daily,expiry\nRice,1,10,9,1,2027-01-01\nRICE,2,12,10,1,2027-02-01'
]) assert.throws(()=>parseInventoryCsv(bad));
console.log('CSV importer checks passed.');

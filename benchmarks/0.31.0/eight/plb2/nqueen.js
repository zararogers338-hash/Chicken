'use strict';
// PLB2 iterative bit mask algorithm, one stack entry per row.
function solve(n) {
  let l = new Int32Array(n), c = new Int32Array(n), r = new Int32Array(n), next = new Int32Array(n);
  let row=0, count=0, mask=(1<<n)-1;
  while(row>=0){
    const free=mask & ~(l[row]|c[row]|r[row]);
    let col=next[row];
    if ((free>>>col)===0) {next[row--]=0; continue}
    if (row===n-1) {count++; row--; continue}
    while ((free & (1<<col))===0) col++;
    const bit=1<<col; next[row]=col+1;
    l[row+1]=((l[row]|bit)<<1)&mask;
    c[row+1]=c[row]|bit;
    r[row+1]=(r[row]|bit)>>>1;
    row++;
  }
  return count;
}
console.log(solve(+process.argv[2]));

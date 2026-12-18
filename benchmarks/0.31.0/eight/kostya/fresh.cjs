
function main() {

let input=new Uint8Array(131072); let enc=new Uint8Array(174764); let back=new Uint8Array(131072); let tab=new Int32Array(64); let rev=new Int32Array(128);
let i=0;let t=0;let j=0;let a=0;let b=0;let c=0; let sum=0;
while(i<64){
 if(i<26){tab[i]=i+65;}else if(i<52){tab[i]=i+71;}else if(i<62){tab[i]=i-4;}else if(i==62){tab[i]=43;}else{tab[i]=47;}
 rev[tab[i]]=i;i=i+1;
}
i=0;while(i<131072){input[i]=Number(97);i=i+1;}
while(t<@N@){
enc=new Uint8Array(174764);back=new Uint8Array(131072);
 i=0;j=0;
 while(i<131070){
  a=Math.trunc(input[i]);b=Math.trunc(input[i+1]);c=Math.trunc(input[i+2]);
  enc[j]=Number(tab[Math.trunc(a/4)]);enc[j+1]=Number(tab[(a%4)*16+Math.trunc(b/16)]);enc[j+2]=Number(tab[(b%16)*4+Math.trunc(c/64)]);enc[j+3]=Number(tab[c%64]);
  i=i+3;j=j+4;
 }
 a=Math.trunc(input[i]);b=Math.trunc(input[i+1]);
 enc[j]=Number(tab[Math.trunc(a/4)]);enc[j+1]=Number(tab[(a%4)*16+Math.trunc(b/16)]);enc[j+2]=Number(tab[(b%16)*4]);enc[j+3]=Number(61);
 sum=sum+Math.trunc(enc[t%174764]);
 j=0;i=0;
 while(j<174760){
  a=rev[Math.trunc(enc[j])];b=rev[Math.trunc(enc[j+1])];c=rev[Math.trunc(enc[j+2])];
  back[i]=Number(a*4+Math.trunc(b/16)); back[i+1]=Number((b%16)*16+Math.trunc(c/4));back[i+2]=Number((c%4)*64+rev[Math.trunc(enc[j+3])]);
  i=i+3;j=j+4;
 }
 a=rev[Math.trunc(enc[j])];b=rev[Math.trunc(enc[j+1])];c=rev[Math.trunc(enc[j+2])];
 back[i]=Number(a*4+Math.trunc(b/16));back[i+1]=Number((b%16)*16+Math.trunc(c/4));
 sum=sum+Math.trunc(back[t%131072]); t=t+1;
}
i=0;
while(i<131072){if(back[i]!=input[i]){console.log(-1);}i=i+1;}
console.log(sum);console.log(174764*t);console.log(131072*t);
}
main()

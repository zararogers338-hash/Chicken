
function main() {

let n=@N@;
let a=new Int32Array(@N@); let b=new Int32Array(@N@); let count=new Int32Array(@N@);
let i=0; let p=0; let f=0; let flips=0; let peak=0; let check=0; let r=n;
let k=0; let v=0; let j=0;
while(i<n){a[i]=i;i=i+1;}
while (r<n+1){
 while(r>1){count[r-1]=r;r=r-1;}
 if(a[0]!=0){
  i=0;while(i<n){b[i]=a[i];i=i+1;}
  flips=0; k=b[0];
  while(k>0){
   i=0;j=k;
   while(i<j){v=b[i];b[i]=b[j];b[j]=v;i=i+1;j=j-1;}
   flips=flips+1;k=b[0];
  }
  if(flips>peak){peak=flips;}
  if(p%2==0){check=check+flips;}else{check=check-flips;}
 }
 p=p+1;
 f=0;
 while(f==0 && r<n){
  v=a[0];j=0;
  while(j<r){a[j]=a[j+1];j=j+1;}
  a[r]=v;
  count[r]=count[r]-1;
  if(count[r]>0){f=1;}else{r=r+1;}
 }
 if(r==n){r=n+1;}
}
console.log(check);console.log(peak);console.log(p);
}
main()

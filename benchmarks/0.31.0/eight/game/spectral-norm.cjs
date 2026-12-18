
function main() {

let u=new Float64Array(@N@); let v=new Float64Array(@N@); let w=new Float64Array(@N@);
let i=0; let j=0; let t=0; let s=0.0; let a=0.0; let b=0.0;
while(i<@N@){u[i]=1.0;i=i+1;}
while(t<10){
 i=0;
 while(i<@N@){
  j=0;s=0.0;
  while(j<@N@){
   s=s+u[j]*(1.0/Number((i+j)*(i+j+1)/2+i+1));
   j=j+1;
  }
  w[i]=s;i=i+1;
 }
 i=0;
 while(i<@N@){
  j=0;s=0.0;
  while(j<@N@){
   s=s+w[j]*(1.0/Number((i+j)*(i+j+1)/2+j+1));
   j=j+1;
  }
  v[i]=s;i=i+1;
 }
 i=0;
 while(i<@N@){
  j=0;s=0.0;
  while(j<@N@){
   s=s+v[j]*(1.0/Number((i+j)*(i+j+1)/2+i+1));
   j=j+1;
  }
  w[i]=s;i=i+1;
 }
 i=0;
 while(i<@N@){
  j=0;s=0.0;
  while(j<@N@){
   s=s+w[j]*(1.0/Number((i+j)*(i+j+1)/2+j+1));
   j=j+1;
  }
  u[i]=s;i=i+1;
 }
 t=t+1;
}
i=0;
while(i<@N@){a=a+u[i]*v[i];b=b+v[i]*v[i];i=i+1;}
s=1.0;i=0;
while(i<10){s=(s+(a/b)/s)*0.5;i=i+1;}
console.log(s);
}
main()

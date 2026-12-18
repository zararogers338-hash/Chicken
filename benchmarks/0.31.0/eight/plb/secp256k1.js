// Public benchmark vector only. This is variable-time code.
const p=(1n<<256n)-(1n<<32n)-977n;
const bits=0x2dee927079283c3c4fca3ef970ff4d38b64592e3fe0ab0dad9132d70b5bc7693n.toString(2);
let x=0x79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798n;
let y=0x483ada7726a3c4655da4fbfc0e1108a8fd17b448a68554199c47d08ffb10d4b8n;
function power(a,b) {
  let t=1n;
  while(b>0n){
    if(b&1n)t=t*a%p;
    b>>=1n;
    a=a*a%p;
  }
  return t;
}
for(let i=0;i<Number(process.argv[2]);i++){
  const u=x,v=y;
  let z=1n;
  for(let j=1;j<bits.length;j++){
    const yy=y*y%p,m=3n*x*x%p,s=4n*x*yy%p;
    x=(m*m-2n*s)%p;
    z=2n*y*z%p;
    y=(m*(s-x)-8n*yy*yy)%p;
    if(bits[j]==='1') {
      const zz=z*z%p,h=(u*zz-x)%p,r=(v*zz*z-y)%p;
      const hh=h*h%p,hhh=hh*h%p,w=x*hh%p;
      x=(r*r-hhh-2n*w)%p;
      y=(r*(w-x)-y*hhh)%p;
      z=z*h%p;
    }
  }
  const a=power(z,p-2n),aa=a*a%p;
  x=(x*aa%p+p)%p;
  y=(y*aa*a%p+p)%p;
}
for(let i=240n;i>=0n;i-=16n) {
  console.log(Number(x>>i&65535n));
  console.log(Number(y>>i&65535n));
}

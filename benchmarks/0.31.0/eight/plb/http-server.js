const http=require('node:http'), n=Number(process.argv[2]), host='127.0.0.1';
const server=http.createServer((q,r)=>{
  let data='';
  q.on('data',d=>data+=d);
  q.on('end',()=>{
    const v=JSON.parse(data).value;
    r.writeHead(200,{'Content-Type':'text/plain','Content-Length':String(v).length,'Connection':'close'});
    r.end(String(v));
  });
});
function request(value) {
  return new Promise((resolve,reject)=>{
    const data=JSON.stringify({value});
    const opts={host,path:'/',port:server.address().port,agent:false,method:'POST',
      headers:{'Content-Type':'application/json','Content-Length':data.length,'Connection':'close'}};
    http.request(opts,r=>{
      let body='';
      r.on('data',s=>body+=s);
      r.on('end',()=>r.statusCode===200&&Number(body)===value?resolve(Number(body)):reject(Error('bad reply')));
    }).on('error',reject).end(data);
  });
}
server.listen(0,host,async()=>{
  let sum=0;
  for(let i=1;i<=n;i++)sum+=await request(i);
  server.close();
  console.log(sum);
});

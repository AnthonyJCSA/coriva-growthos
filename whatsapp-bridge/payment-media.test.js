'use strict';
const test=require('node:test');const assert=require('node:assert/strict');const {sendReply}=require('./payment-media');
class Media{constructor(mime,data,name){Object.assign(this,{mime,data,name})}}
test('QR bytes and caption use one inbound response at the physical address',async()=>{
 const calls=[];const client={sendMessage:async(...args)=>{calls.push(args);return {id:'qa'}}};
 const result=await sendReply(client,Media,'51900000000@c.us',{reply:'Pago pendiente de revisión',media:{mime:'image/png',data:'YWJj'}});
 assert.deepEqual(result,{id:'qa'});assert.equal(calls.length,1);assert.equal(calls[0][0],'51900000000@c.us');assert.deepEqual(calls[0][1],new Media('image/png','YWJj','QR-CORIVA'));assert.equal(calls[0][2].caption,'Pago pendiente de revisión');
});
test('reject unknown MIME or oversized image; preserve text replies',async()=>{
 const calls=[];const client={sendMessage:async(...args)=>calls.push(args)};
 await assert.rejects(sendReply(client,Media,'test@lid',{reply:'x',media:{mime:'text/html',data:'YWJj'}}));
 await assert.rejects(sendReply(client,Media,'test@lid',{reply:'x',media:{mime:'image/png',data:'a'.repeat(2796205)}}));
 assert.equal(calls.length,0);await sendReply(client,Media,'test@lid',{reply:'Hola'});assert.equal(calls[0][1],'Hola');
});

'use strict';
const crypto=require('node:crypto');
/** Accept direct one-to-one identifiers only; @lid is an opaque account ID, NOT a phone. */
function privateType(message){
  if (!message || message.fromMe) return 'own';
  const from=message.from;
  if (typeof from!=='string'||!(/^(?:[^@\s]+)@(c\.us|lid)$/.test(from))) return 'non_private';
  if (!message.id) return 'missing_id';
  return 'direct';
}
function isPrivateInbound(message){ return privateType(message)==='direct'; }
function stableEventId(message){
  if(!message || !message.id) return null;
  const id=message.id;
  const raw=(typeof id._serialized==='string'&&id._serialized)||(typeof id.$1==='string'&&id.$1);
  if(raw) return raw.length<=220 ? raw : crypto.createHash('sha256').update('wa-serialized:'+raw).digest('hex');
  // Older and current WhatsApp builds sometimes expose only id.id.
  if(typeof id.id!=='string' || id.id.length<4) return null;
  return crypto.createHash('sha256').update('wa-msg:'+message.from+'|'+id.id+'|'+String(message.timestamp??'')).digest('hex');
}
function acceptableReply(response){
  return Boolean(response&&response.send===true&&typeof response.reply==='string'&&response.reply.trim().length&&response.reply.length<=650&&response.message_id);
}
module.exports={privateType,isPrivateInbound,stableEventId,acceptableReply};

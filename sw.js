const version='status-hub-shell-v1'
const shell=['/','/manifest.webmanifest','/Icon.png','/assets/icon-192.png',
 '/assets/headername.png','/assets/maddsdark.png','/assets/instagram.png','/assets/yt_icon_red_digital.png']
self.addEventListener('install',event=>{
 event.waitUntil(caches.open(version).then(cache=>cache.addAll(shell)).then(()=>self.skipWaiting()))
})
self.addEventListener('activate',event=>{
 event.waitUntil((async()=>{
  for(const key of await caches.keys()){
   if(key.startsWith('status-hub-shell-') && key!==version)await caches.delete(key)
  }
  await self.clients.claim()
 })())
})
self.addEventListener('fetch',event=>{
 const req=event.request, url=new URL(req.url)
 if(req.method!=='GET'||url.origin!==self.location.origin||!shell.includes(url.pathname))return
 event.respondWith((async()=>{
  const cache=await caches.open(version)
  try{
   const response=await fetch(req)
   if(response.ok && !response.redirected){
    await cache.put(url.pathname,response.clone()).catch(()=>{})
    return response
   }
   return await cache.match(url.pathname)||response
  }catch{
   return await cache.match(url.pathname)||Response.error()
  }
 })())
})

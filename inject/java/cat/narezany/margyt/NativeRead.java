package cat.narezany.margyt;
/** Small verified model accessors; cache misses, avoid repeated method scans. */
final class NativeRead {
 private static final Object MISSING=new Object();
 private static final int MOST=256;
 /**
  * Per class, then per name: no key string is built on the hot path.
  *
  * `Feed.advert` asks an item for `_isAd` while a page is filtered, so a name
  * lookup used to run -- and allocate its key -- for every post, every scroll.
  */
 private static final java.util.concurrent.ConcurrentHashMap<Class<?>,
   java.util.concurrent.ConcurrentHashMap<String,Object>> methods=
     new java.util.concurrent.ConcurrentHashMap<>();
 private static final java.util.concurrent.ConcurrentHashMap<Class<?>,
   java.util.concurrent.ConcurrentHashMap<String,Object>> fields=
     new java.util.concurrent.ConcurrentHashMap<>();
 private static java.util.concurrent.ConcurrentHashMap<String,Object> book(
   java.util.concurrent.ConcurrentHashMap<Class<?>,
     java.util.concurrent.ConcurrentHashMap<String,Object>> all,Class<?> type){
  java.util.concurrent.ConcurrentHashMap<String,Object> held=all.get(type);
  if(held!=null)return held;
  if(all.size()>=MOST)return null;
  java.util.concurrent.ConcurrentHashMap<String,Object> made=
    new java.util.concurrent.ConcurrentHashMap<>();
  held=all.putIfAbsent(type,made);
  return held==null?made:held;
 }
 static Object get(Object object,String name){
  if(object==null)return null;
  Class<?> type=object.getClass();
  try{
   java.util.concurrent.ConcurrentHashMap<String,Object> known=book(methods,type);
   Object held=known==null?null:known.get(name);
   if(held==null){
    try{java.lang.reflect.Method made=type.getMethod(name);made.setAccessible(true);held=made;}
    catch(NoSuchMethodException absent){held=MISSING;}
    if(known!=null){Object raced=known.putIfAbsent(name,held);if(raced!=null)held=raced;}
   }
   return held==MISSING?null:((java.lang.reflect.Method)held).invoke(object);
  }catch(Throwable error){return null;}
 }
 static Object field(Object object,String name){
  if(object==null)return null;
  Class<?> type=object.getClass();
  try{
   java.util.concurrent.ConcurrentHashMap<String,Object> known=book(fields,type);
   Object held=known==null?null:known.get(name);
   if(held==null){
    try{held=type.getField(name);}
    catch(NoSuchFieldException absent){held=MISSING;}
    if(known!=null){Object raced=known.putIfAbsent(name,held);if(raced!=null)held=raced;}
   }
   return held==MISSING?null:((java.lang.reflect.Field)held).get(object);
  }catch(Throwable error){return null;}
 }
 static long number(Object object){return object instanceof Number?((Number)object).longValue():0;}
 static String string(Object object){return object instanceof String?(String)object:"";}
 static String uid(Object user){return string(get(user,"getUid"));}
 static String aid(Object post){return string(get(post,"getAid"));}
 static Object item(Object component){
  // 47.2.41: ReusedAssem.LLJJJJLIIL -> 1B0Z.LL is VideoItemParams.
  Object payload=field(field(component,"LLJJJJLIIL"),"LL");if(payload!=null)return payload;
  try{Class<?> type=Class.forName("com.bytedance.assem.arch.reused.ReusedAssem");return Class.forName("X.0cP2").getMethod("LIZ",type).invoke(null,component);}catch(Throwable ignored){return null;}
 }
 static void floating(Object object,String name,float value)throws Exception{
  java.lang.reflect.Method method=object.getClass().getMethod(name,float.class);method.setAccessible(true);method.invoke(object,value);
 }
}

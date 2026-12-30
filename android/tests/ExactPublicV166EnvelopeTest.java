package com.flightnexus.flightdeck;
import java.io.*;
import java.nio.file.*;
import java.security.*;
import java.util.*;
import static com.flightnexus.flightdeck.PublicStableVerifier.*;
/** Verifies the exact approved envelope once created by the protected signer, with synthetic release metadata only. */
final class ExactPublicV166EnvelopeTest {
 public static void main(String[] args)throws Exception{
  if(args.length!=2)throw new IllegalArgumentException("Envelope and APK paths");
  Path envelope=Paths.get(args[0]),apk=Paths.get(args[1]);
  Trust t=PublicReleaseConfig.trust();
  Installed i=new Installed("public-stable",PKG,164,164,t.signer);
  Release r=new Release(t.repo,"v0.28.1",false,false,Collections.singletonList(apk.getFileName().toString()));
  Meta m=release(t,i,r,Files.readAllBytes(envelope));
  require(m.version==166&&m.size==6705316L&&m.hash.equals("15109c4770216300b9afcd3727f3e09c0bc9c63136a831da4622556287cc858d"),"exact artifact metadata");
  try(InputStream in=Files.newInputStream(apk)){bytes(m,in,null);}
  archive(t,i,m,new Archive(PKG,166,Collections.singletonList(t.signer),true));
  // Android PackageManager/OS signing verified independently by actual emulator install; archive object here is a mock.
  try{release(t,new Installed("public-stable",PKG,166,166,t.signer),r,Files.readAllBytes(envelope));throw new AssertionError("accepted same version");}catch(Rejected good){}
  try{release(t,i,new Release(t.repo,"v0.28.0",false,false,r.assets),Files.readAllBytes(envelope));throw new AssertionError("accepted wrong tag");}catch(Rejected good){}
  try{release(t,new Installed("owner",PKG,164,164,t.signer),r,Files.readAllBytes(envelope));throw new AssertionError("accepted owner channel");}catch(Rejected good){}
  System.out.println("PASS exact public v166 approved envelope, pinned key, v0.28.1 identity, bytes/hash and antirollback/channel rejection");
 }
}

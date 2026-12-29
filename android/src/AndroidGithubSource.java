package com.flightnexus.flightdeck;

/** Optional adapter for the public-only APK. Do not wire a default configuration in this fixture. */
final class AndroidGithubSource implements PublicNativeUpdater.Source {
  private final GithubPublicSource snapshot;
  AndroidGithubSource(GithubPublicSource snapshot) {
    if(snapshot==null)throw new IllegalArgumentException("public release snapshot required");
    this.snapshot=snapshot;
  }
  public PublicStableVerifier.Release release() {return snapshot.release();}
  public byte[] signedManifest() throws java.io.IOException {return snapshot.signedManifest();}
  public java.io.InputStream openExactAsset(String name,long bytes) throws java.io.IOException {return snapshot.openExactAsset(name,bytes);}
}


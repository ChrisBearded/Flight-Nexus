package com.flightnexus.flightdeck;
import java.security.KeyFactory;
import java.security.PublicKey;
import java.security.spec.X509EncodedKeySpec;
import java.util.Base64;
/** Public keys and public repository identity only; no enrollment or private fallback. */
final class PublicReleaseConfig {
  static final long REPOSITORY_ID=1517315364L;
  static final String REPOSITORY="ChrisBearded/Flight-Nexus";
  static final String APK_SIGNER="47aa3e29dd598d790104b8fe52c5cc6bb907238461adb1c80a40a7842dcb43e1";
  static final String RELEASE_SPKI="MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAsO9RtxiEW6TrR8jb2gzqq5jxEXotQnoI9LCpVtrfxvlIvxy3JH3psHYRXL025644AeXMnKh010Pm9WK9uHOus+smphO+zkZfrHqU5Gd/Q96oTZsROCqQcihtPRLjMQEg9ZxQsxZ4//K31Fk97kYQ6C4wAHko7onvArYSVQofLqn4kA0Ul5OdCCCO6LD1ZkUE0+dvlNi8HEEfEXnrces3VUKK+dCYKzLZZhU5oKal/ULwL4TZerPw/PMd+N+Hqs75aILW7N1ev8z7rbPZRQupURPNweaTsdfO8OOxWc6gQazxX7NAh3SzvjuBj1GQ0G1vgtrrr2kGsWMN/arRdQN1gwmp6n1uz+EhBldAooUoEtjtYIkGOF72CVmt5k6e2s/FEv2fNlltxZEKYVEmddbviLIvein3z5iEYeU/+p2ij2FHp2e1R2TdSJszXIqOzZMtbSgcryzkerTOR/Pw5r+mRklnmrkivJcJiL0xZUUOrBZWPTf/U+L0PZhDHjfwqw+hAgMBAAE=";
  static final String INTERFACE_SPKI="MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAplRNHa/zF6jdTNgakUMQ/Df6hxX/ZYYJLWD/FwX8wE2xc7dB0CNKMYWHI/QMKV66S2PrtuaR7kl92JTKknT/9XCjtiGY17+OKhjun28nyiJzry7XOrO4dMz7FwCPM0yhE7sRFu0s64s0l6LzORLNg588JcR7D9vSjkgVcLjr1MIxT0mntWPu2QqdgQrGZNzUo5tSPNUQqQFnyrwOVwTqUQ9P2CMKpFCQC2VWHU2Ul1p/TGtaE0NHfxYDzxv+GruE0BgfqmVFa2Yitw5IiFLE02tNSjrlQ7FSsAfi4qPduCnLWoHI7CJwj1KozWguzgOpiNDO71LaeWZaE1vLEVzW5gUgfJ7DVsTYKu7WiLpI06OvqM4YuJ0c/GoMEmJ7oTHN7u0Xj3ffFJ0bZUd25MD7j6QoNEoyzIz0sZKFekcSJu7SLV4VLwN54Q8dexdumWCJjhcTIQIXq2g1cdhiKeggY+pAM8/rbTVGXBr3Bvv/qRyOLC4nZvjq7DNh9D9bO849AgMBAAE=";
  static PublicKey key(String b64)throws Exception {
    return KeyFactory.getInstance("RSA").generatePublic(new X509EncodedKeySpec(Base64.getDecoder().decode(b64)));
  }
  static PublicStableVerifier.Trust trust()throws Exception {
    return new PublicStableVerifier.Trust(REPOSITORY,APK_SIGNER,key(RELEASE_SPKI),key(INTERFACE_SPKI));
  }
  static GithubPublicSource.Pin repository()throws java.io.IOException {
    return new GithubPublicSource.Pin(REPOSITORY_ID,REPOSITORY);
  }
}

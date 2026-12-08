'use strict';
window.DEUNGGI_KAKAO_READY = new Promise((resolve, reject) => {
  const key = window.DEUNGGI_CONFIG?.KAKAO_JS_KEY;
  if (!key) { reject(new Error('KAKAO_JS_KEY is not configured.')); return; }
  const script = document.createElement('script');
  script.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${encodeURIComponent(key)}&libraries=clusterer&autoload=false`;
  script.onload = () => window.kakao?.maps ? window.kakao.maps.load(resolve) : reject(new Error('Kakao Maps SDK did not initialize.'));
  script.onerror = () => reject(new Error('Kakao Maps SDK could not load.'));
  document.head.appendChild(script);
});

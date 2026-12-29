// Pixel-only DXGI capture. Only copy the foreground game's client rectangle.
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <wrl/client.h>
#include <immintrin.h>
using Microsoft::WRL::ComPtr;
struct Camera {
 ComPtr<ID3D11Device> dev;
 ComPtr<ID3D11DeviceContext> ctx;
 ComPtr<IDXGIOutputDuplication> dup;
 ComPtr<ID3D11Texture2D> staging;
 RECT bounds{};
 bool init(HWND h){
  ComPtr<IDXGIFactory1> f;
  if(FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&f))))return false;
  for(UINT i=0;;i++){
   ComPtr<IDXGIAdapter1> a;
   if(FAILED(f->EnumAdapters1(i,&a)))break;
   for(UINT j=0;;j++){
    ComPtr<IDXGIOutput> o;
    if(FAILED(a->EnumOutputs(j,&o)))break;
    DXGI_OUTPUT_DESC desc{};
    if(FAILED(o->GetDesc(&desc))||desc.Monitor!=MonitorFromWindow(h,MONITOR_DEFAULTTONULL)||desc.Rotation!=DXGI_MODE_ROTATION_IDENTITY)continue;
    bounds=desc.DesktopCoordinates;
    ComPtr<IDXGIOutput1> out;
    if(FAILED(o.As(&out))||FAILED(D3D11CreateDevice(a.Get(),D3D_DRIVER_TYPE_UNKNOWN,nullptr,0,nullptr,0,D3D11_SDK_VERSION,&dev,nullptr,&ctx))||FAILED(out->DuplicateOutput(dev.Get(),&dup)))return false;
    D3D11_TEXTURE2D_DESC d{};
    d.Width=2560;d.Height=1387;d.MipLevels=d.ArraySize=d.SampleDesc.Count=1;
    d.Format=DXGI_FORMAT_B8G8R8A8_UNORM;d.Usage=D3D11_USAGE_STAGING;d.CPUAccessFlags=D3D11_CPU_ACCESS_READ;
    return SUCCEEDED(dev->CreateTexture2D(&d,nullptr,&staging));
   }
  }
  return false;
 }
 int read(HWND h,int x,int y,unsigned char* p){
  if(h!=GetForegroundWindow()||x<bounds.left||y<bounds.top||x+2560>bounds.right||y+1387>bounds.bottom)return -1;
  DXGI_OUTDUPL_FRAME_INFO info{};
  ComPtr<IDXGIResource> r;
  HRESULT hr=dup->AcquireNextFrame(38,&info,&r);
  if(FAILED(hr))return hr==DXGI_ERROR_WAIT_TIMEOUT?0:-1;
  ComPtr<ID3D11Texture2D> src;
  if(FAILED(r.As(&src))){dup->ReleaseFrame();return -1;}
  UINT l=x-bounds.left,t=y-bounds.top;
  D3D11_BOX b{l,t,0,l+2560,t+1387,1};
  ctx->CopySubresourceRegion(staging.Get(),0,0,0,0,src.Get(),0,&b);
  dup->ReleaseFrame();
  D3D11_MAPPED_SUBRESOURCE m{};
  if(FAILED(ctx->Map(staging.Get(),0,D3D11_MAP_READ,0,&m)))return -1;
  for(int j=0;j<1387;j++)memcpy(p+j*10240,(char*)m.pData+j*m.RowPitch,10240);
  ctx->Unmap(staging.Get(),0);
  return 1;
 }
};
#define API extern "C" __declspec(dllexport)
API Camera* start_camera(HWND h){auto p=new Camera;if(p->init(h))return p;delete p;return nullptr;}
API int pixels(Camera* c,HWND h,int x,int y,unsigned char* p){return c->read(h,x,y,p);}
API void release_camera(Camera* c){delete c;}
// Exact pixel area weights for the enrolled 2560x1387 -> 64x36 grid.
// Sum 40 interleaved RGB pixels per row with SIMD, then weight partial rows.
API void tiny(const unsigned char* src,unsigned char* out){
 for(int y=0;y<36;y++){
  int sum[192]={};
  int top=y*1387,bot=top+1387;
  for(int j=top/36;j*36<bot;j++){
   int w=min(bot,(j+1)*36)-max(top,j*36);
   for(int i=0;i<64;i++){
    auto p=src+j*7680+i*120;
    __m128i u=_mm_setzero_si128(),v=u,z=u;
    for(int k=0;k<5;k++,p+=24){
     u=_mm_add_epi16(u,_mm_unpacklo_epi8(_mm_loadl_epi64((const __m128i*)p),_mm_setzero_si128()));
     v=_mm_add_epi16(v,_mm_unpacklo_epi8(_mm_loadl_epi64((const __m128i*)(p+8)),_mm_setzero_si128()));
     z=_mm_add_epi16(z,_mm_unpacklo_epi8(_mm_loadl_epi64((const __m128i*)(p+16)),_mm_setzero_si128()));
    }
    unsigned short a[24];
    _mm_storeu_si128((__m128i*)a,u);_mm_storeu_si128((__m128i*)(a+8),v);_mm_storeu_si128((__m128i*)(a+16),z);
    for(int c=0;c<3;c++)sum[i*3+c]+=w*(a[c]+a[c+3]+a[c+6]+a[c+9]+a[c+12]+a[c+15]+a[c+18]+a[c+21]);
   }
  }
  for(int k=0;k<192;k++)*out++=(sum[k]+27740)/55480;
 }
}


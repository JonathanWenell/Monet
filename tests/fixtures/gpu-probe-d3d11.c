/* Render through the default hardware adapter and verify a GPU readback
 * under Proton. No display, audio, account or game content is required.
 * zig cc -target x86_64-windows-gnu gpu-probe-d3d11.c -ld3d11 -ldxguid -o probe.exe
 */
#define COBJMACROS
#include <d3d11.h>
#include <stdio.h>
#include <stdlib.h>

#define CHECK(call) do { \
    HRESULT hr = (call); \
    if (FAILED(hr)) { \
        fprintf(stderr, "D3D11 line %d failed with 0x%08lx\n", __LINE__, (unsigned long) hr); \
        return 1; \
    } \
} while (0)

int main(int argc, char **argv)
{
    ID3D11Device *device;
    ID3D11DeviceContext *context;
    IDXGIDevice *dxgi;
    IDXGIAdapter *adapter;
    DXGI_ADAPTER_DESC gpu;
    CHECK(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0, NULL, 0,
                            D3D11_SDK_VERSION, &device, NULL, &context));
    CHECK(ID3D11Device_QueryInterface(device, &IID_IDXGIDevice, (void **) &dxgi));
    CHECK(IDXGIDevice_GetAdapter(dxgi, &adapter));
    CHECK(IDXGIAdapter_GetDesc(adapter, &gpu));

    D3D11_TEXTURE2D_DESC desc = {
        .Width = 128, .Height = 128, .MipLevels = 1, .ArraySize = 1,
        .Format = DXGI_FORMAT_R8G8B8A8_UNORM, .SampleDesc = {1, 0},
        .Usage = D3D11_USAGE_DEFAULT, .BindFlags = D3D11_BIND_RENDER_TARGET
    };
    ID3D11Texture2D *target, *staging;
    ID3D11RenderTargetView *view;
    CHECK(ID3D11Device_CreateTexture2D(device, &desc, NULL, &target));
    CHECK(ID3D11Device_CreateRenderTargetView(device, (ID3D11Resource *) target, NULL, &view));
    desc.Usage = D3D11_USAGE_STAGING;
    desc.BindFlags = 0;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    CHECK(ID3D11Device_CreateTexture2D(device, &desc, NULL, &staging));
    const FLOAT rgba[] = {1, 0, 1, 1};
    ID3D11DeviceContext_ClearRenderTargetView(context, view, rgba);
    ID3D11DeviceContext_CopyResource(context, (ID3D11Resource *) staging, (ID3D11Resource *) target);
    D3D11_MAPPED_SUBRESOURCE mapped;
    CHECK(ID3D11DeviceContext_Map(context, (ID3D11Resource *) staging, 0, D3D11_MAP_READ, 0, &mapped));
    const BYTE *pixel = (const BYTE *) mapped.pData + 64 * mapped.RowPitch + 64 * 4;
    int ok = pixel[0] == 255 && pixel[1] == 0 && pixel[2] == 255 && pixel[3] == 255;
    ID3D11DeviceContext_Unmap(context, (ID3D11Resource *) staging, 0);
    /* Proton may detach the console. Accept a fresh result path for automation. */
    const char *path = argc == 2 ? argv[1] : getenv("MONET_GPU_PROBE_RESULT");
    FILE *result = path ? fopen(path, "wx") : stdout;
    if (!result)
        return 2;
    fprintf(result, "D3D11 %ls (%04x:%04x) readback %s\n", gpu.Description, gpu.VendorId, gpu.DeviceId,
            ok ? "OK" : "FAILED");
    if (result != stdout && fclose(result))
        return 3;
    ID3D11RenderTargetView_Release(view);
    ID3D11Texture2D_Release(staging);
    ID3D11Texture2D_Release(target);
    IDXGIAdapter_Release(adapter);
    IDXGIDevice_Release(dxgi);
    ID3D11DeviceContext_Release(context);
    ID3D11Device_Release(device);
    return ok ? 0 : 1;
}

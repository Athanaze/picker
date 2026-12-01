// fdtd3d_cuda.cu — GPU-Accelerated 3D Yee FDTD Full-Wave Maxwell Solver with
// Roden-Gedney CPML Absorbing Boundaries, Lossy FR-4 Dielectric, PEC Copper
// Sheets & Vias, and Exact Semi-Implicit Lumped Resistive/Capacitive Ports.
//
// Build:
//   /opt/cuda/bin/nvcc -O3 -arch=sm_86 --allow-unsupported-compiler fdtd3d_cuda.cu -o fdtd3d_cuda
//
// Interface:
//   ./fdtd3d_cuda <config.bin> <out_dir>
//
// Binary config format (little-endian):
//   Header (int32):
//     Nx, Ny, Nz, nsteps, npml, nports, nprobes_j, dump_field_step, k_bcu, k_fcu
//   Header (float64):
//     dx, dy, dz, dt, eps_r_fr4, sigma_fr4
//   Arrays:
//     uint8  mat_ez[Nx*Ny*Nz]   (0=air, 1=FR4, 2=PEC)
//     uint8  mat_ex[Nx*Ny*Nz]   (0=air, 1=FR4, 2=PEC, 3=interface_avg)
//     uint8  mat_ey[Nx*Ny*Nz]   (0=air, 1=FR4, 2=PEC, 3=interface_avg)
//   Ports (nports records):
//     int32  port_type (0=res_load, 1=vsrc_gauss, 2=vsrc_waveform, 3=rc_load,
//                       4=noninvasive_probe_Ix, 5=noninvasive_probe_Iy)
//     int32  i0, i1, j0, j1, k0, k1  (Ez edges in [i0..i1], [j0..j1], [k0..k1-1])
//     float64 R_tot, C_tot, p1, p2, p3  (for gauss: amp, t0, tw; for waveform: read float32[nsteps])
//     (if port_type == 2: followed by float32 waveform[nsteps])

#include <cuda_runtime.h>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <cstring>
#include <cmath>
#include <vector>
#include <string>

static const double EPS0 = 8.8541878128e-12;
static const double MU0  = 1.25663706212e-6;
static const double C0   = 299792458.0;

#define CUDA_CHECK(call) do { \
    cudaError_t err = (call); \
    if (err != cudaSuccess) { \
        fprintf(stderr, "CUDA error %s:%d: %s\n", __FILE__, __LINE__, cudaGetErrorString(err)); \
        exit(1); \
    } \
} while (0)

struct PortSpec {
    int type;       // 0=R load, 1=Gauss Vsrc, 2=Waveform Vsrc, 3=RC load
    int i0, i1, j0, j1, k0, k1;
    double R_tot, C_tot, p1, p2, p3;
    std::vector<float> wave;
};

struct DevPort {
    int type;
    int i0, i1, j0, j1, k0, k1;
    float R_cell;      // per-Ez-edge resistance
    float C_cell;      // per-Ez-edge shunt capacitance
    float inv_Nz;      // 1 / (k1 - k0)
    float inv_Ncol;    // 1 / ((i1-i0+1)*(j1-j0+1))
    float p1, p2, p3;
    float *d_wave;     // optional waveform[nsteps]
};

__host__ __device__ __forceinline__ int idx3(int i, int j, int k, int Ny, int Nz) {
    return (i * Ny + j) * Nz + k;
}

// Compute 1D CPML coefficients along an axis of length N with npml cells on each end
static void make_cpml_1d(int N, int npml, double d, double dt, double eps_eff,
                         std::vector<float> &b_e, std::vector<float> &c_e, std::vector<float> &inv_k_e,
                         std::vector<float> &b_h, std::vector<float> &c_h, std::vector<float> &inv_k_h) {
    b_e.assign(N, 0.0f); c_e.assign(N, 0.0f); inv_k_e.assign(N, 1.0f);
    b_h.assign(N, 0.0f); c_h.assign(N, 0.0f); inv_k_h.assign(N, 1.0f);

    double m = 3.5;
    double ma = 1.0;
    double kappa_max = 7.0;
    double alpha_max = 0.05;
    double sigma_max = 0.8 * (m + 1.0) / (150.0 * M_PI * d * sqrt(eps_eff));

    auto fill_one = [&](double dist_norm, float &b, float &c, float &ik) {
        if (dist_norm <= 0.0) {
            b = 0.0f; c = 0.0f; ik = 1.0f; return;
        }
        if (dist_norm > 1.0) dist_norm = 1.0;
        double sigma = sigma_max * pow(dist_norm, m);
        double kappa = 1.0 + (kappa_max - 1.0) * pow(dist_norm, m);
        double alpha = alpha_max * pow(1.0 - dist_norm, ma);
        double bv = exp(-(sigma / kappa + alpha) * dt / EPS0);
        double denom = sigma * kappa + kappa * kappa * alpha;
        double cv = (denom > 1e-30) ? (sigma * (bv - 1.0) / denom) : 0.0;
        b = (float)bv;
        c = (float)cv;
        ik = (float)(1.0 / kappa);
    };

    for (int p = 0; p < npml; ++p) {
        // Low side: E at index p (dist from interface npml is npml - p)
        // H at index p + 0.5 (dist from interface npml is npml - p - 0.5)
        double de_lo = (double)(npml - p) / (double)npml;
        double dh_lo = (double)(npml - p - 0.5) / (double)npml;
        fill_one(de_lo, b_e[p], c_e[p], inv_k_e[p]);
        fill_one(dh_lo, b_h[p], c_h[p], inv_k_h[p]);

        // High side: E at index N - 1 - p (interface at N - 1 - npml)
        // H at index N - 2 - p (lives at N - 1.5 - p)
        int ie_hi = N - 1 - p;
        int ih_hi = N - 2 - p;
        double de_hi = (double)(npml - p) / (double)npml;
        double dh_hi = (double)(npml - p - 0.5) / (double)npml;
        if (ie_hi >= 0 && ie_hi < N) fill_one(de_hi, b_e[ie_hi], c_e[ie_hi], inv_k_e[ie_hi]);
        if (ih_hi >= 0 && ih_hi < N) fill_one(dh_hi, b_h[ih_hi], c_h[ih_hi], inv_k_h[ih_hi]);
    }
}

// ============================================================
// H-field Update Kernel (with CPML)
// ============================================================
__global__ void update_H_kernel(
    int Nx, int Ny, int Nz, int npml,
    float dt_mu_dx, float dt_mu_dy, float dt_mu_dz,
    float inv_dx, float inv_dy, float inv_dz, float dt_mu,
    const float * __restrict__ Ex, const float * __restrict__ Ey, const float * __restrict__ Ez,
    float * __restrict__ Hx, float * __restrict__ Hy, float * __restrict__ Hz,
    const float * __restrict__ bx_h, const float * __restrict__ cx_h, const float * __restrict__ ikx_h,
    const float * __restrict__ by_h, const float * __restrict__ cy_h, const float * __restrict__ iky_h,
    const float * __restrict__ bz_h, const float * __restrict__ cz_h, const float * __restrict__ ikz_h,
    // CPML psi arrays (compact slabs of size 2*npml along their respective normal axis)
    float * __restrict__ psi_Hy_x, float * __restrict__ psi_Hz_x,
    float * __restrict__ psi_Hx_y, float * __restrict__ psi_Hz_y,
    float * __restrict__ psi_Hx_z, float * __restrict__ psi_Hy_z
) {
    int k = blockIdx.x * blockDim.x + threadIdx.x;
    int j = blockIdx.y * blockDim.y + threadIdx.y;
    int i = blockIdx.z * blockDim.z + threadIdx.z;
    if (i >= Nx - 1 || j >= Ny - 1 || k >= Nz - 1) return;

    int id = idx3(i, j, k, Ny, Nz);
    int id_ip = id + Ny * Nz;
    int id_jp = id + Nz;
    int id_kp = id + 1;

    float dEz_dy = (Ez[id_jp] - Ez[id]) * inv_dy;
    float dEy_dz = (Ey[id_kp] - Ey[id]) * inv_dz;
    float dEx_dz = (Ex[id_kp] - Ex[id]) * inv_dz;
    float dEz_dx = (Ez[id_ip] - Ez[id]) * inv_dx;
    float dEy_dx = (Ey[id_ip] - Ey[id]) * inv_dx;
    float dEx_dy = (Ex[id_jp] - Ex[id]) * inv_dy;

    float hx_add = -(iky_h[j] * dEz_dy - ikz_h[k] * dEy_dz);
    float hy_add = -(ikz_h[k] * dEx_dz - ikx_h[i] * dEz_dx);
    float hz_add = -(ikx_h[i] * dEy_dx - iky_h[j] * dEx_dy);

    // X-CPML for Hy, Hz
    int ix_slab = -1;
    if (i < npml) ix_slab = i;
    else if (i >= Nx - 1 - npml) ix_slab = npml + (i - (Nx - 1 - npml));
    if (ix_slab >= 0) {
        int pid = (ix_slab * Ny + j) * Nz + k;
        float p_hy = bx_h[i] * psi_Hy_x[pid] + cx_h[i] * dEz_dx;
        float p_hz = bx_h[i] * psi_Hz_x[pid] + cx_h[i] * dEy_dx;
        psi_Hy_x[pid] = p_hy;
        psi_Hz_x[pid] = p_hz;
        hy_add += p_hy;
        hz_add -= p_hz;
    }

    // Y-CPML for Hx, Hz
    int iy_slab = -1;
    if (j < npml) iy_slab = j;
    else if (j >= Ny - 1 - npml) iy_slab = npml + (j - (Ny - 1 - npml));
    if (iy_slab >= 0) {
        int pid = (i * (2 * npml) + iy_slab) * Nz + k;
        float p_hx = by_h[j] * psi_Hx_y[pid] + cy_h[j] * dEz_dy;
        float p_hz = by_h[j] * psi_Hz_y[pid] + cy_h[j] * dEx_dy;
        psi_Hx_y[pid] = p_hx;
        psi_Hz_y[pid] = p_hz;
        hx_add -= p_hx;
        hz_add += p_hz;
    }

    // Z-CPML for Hx, Hy
    int iz_slab = -1;
    if (k < npml) iz_slab = k;
    else if (k >= Nz - 1 - npml) iz_slab = npml + (k - (Nz - 1 - npml));
    if (iz_slab >= 0) {
        int pid = (i * Ny + j) * (2 * npml) + iz_slab;
        float p_hx = bz_h[k] * psi_Hx_z[pid] + cz_h[k] * dEy_dz;
        float p_hy = bz_h[k] * psi_Hy_z[pid] + cz_h[k] * dEx_dz;
        psi_Hx_z[pid] = p_hx;
        psi_Hy_z[pid] = p_hy;
        hx_add += p_hx;
        hy_add -= p_hy;
    }

    Hx[id] += dt_mu * hx_add;
    Hy[id] += dt_mu * hy_add;
    Hz[id] += dt_mu * hz_add;
}

// ============================================================
// E-field Update Kernel (with CPML + Dielectric + PEC)
// ============================================================
__global__ void update_E_kernel(
    int Nx, int Ny, int Nz, int npml,
    float inv_dx, float inv_dy, float inv_dz,
    const float * __restrict__ Ca_lut, const float * __restrict__ Cb_lut,
    const uint8_t * __restrict__ mat_ex, const uint8_t * __restrict__ mat_ey, const uint8_t * __restrict__ mat_ez,
    const float * __restrict__ Hx, const float * __restrict__ Hy, const float * __restrict__ Hz,
    float * __restrict__ Ex, float * __restrict__ Ey, float * __restrict__ Ez,
    const float * __restrict__ bx_e, const float * __restrict__ cx_e, const float * __restrict__ ikx_e,
    const float * __restrict__ by_e, const float * __restrict__ cy_e, const float * __restrict__ iky_e,
    const float * __restrict__ bz_e, const float * __restrict__ cz_e, const float * __restrict__ ikz_e,
    float * __restrict__ psi_Ey_x, float * __restrict__ psi_Ez_x,
    float * __restrict__ psi_Ex_y, float * __restrict__ psi_Ez_y,
    float * __restrict__ psi_Ex_z, float * __restrict__ psi_Ey_z
) {
    int k = blockIdx.x * blockDim.x + threadIdx.x;
    int j = blockIdx.y * blockDim.y + threadIdx.y;
    int i = blockIdx.z * blockDim.z + threadIdx.z;
    if (i < 1 || i >= Nx - 1 || j < 1 || j >= Ny - 1 || k < 1 || k >= Nz - 1) return;

    int id = idx3(i, j, k, Ny, Nz);
    int id_im = id - Ny * Nz;
    int id_jm = id - Nz;
    int id_km = id - 1;

    float dHz_dy = (Hz[id] - Hz[id_jm]) * inv_dy;
    float dHy_dz = (Hy[id] - Hy[id_km]) * inv_dz;
    float dHx_dz = (Hx[id] - Hx[id_km]) * inv_dz;
    float dHz_dx = (Hz[id] - Hz[id_im]) * inv_dx;
    float dHy_dx = (Hy[id] - Hy[id_im]) * inv_dx;
    float dHx_dy = (Hx[id] - Hx[id_jm]) * inv_dy;

    float cx_ex = iky_e[j] * dHz_dy - ikz_e[k] * dHy_dz;
    float cx_ey = ikz_e[k] * dHx_dz - ikx_e[i] * dHz_dx;
    float cx_ez = ikx_e[i] * dHy_dx - iky_e[j] * dHx_dy;

    // X-CPML for Ey, Ez
    int ix_slab = -1;
    if (i < npml) ix_slab = i;
    else if (i >= Nx - npml) ix_slab = npml + (i - (Nx - npml));
    if (ix_slab >= 0) {
        int pid = (ix_slab * Ny + j) * Nz + k;
        float p_ey = bx_e[i] * psi_Ey_x[pid] + cx_e[i] * dHz_dx;
        float p_ez = bx_e[i] * psi_Ez_x[pid] + cx_e[i] * dHy_dx;
        psi_Ey_x[pid] = p_ey;
        psi_Ez_x[pid] = p_ez;
        cx_ey -= p_ey;
        cx_ez += p_ez;
    }

    // Y-CPML for Ex, Ez
    int iy_slab = -1;
    if (j < npml) iy_slab = j;
    else if (j >= Ny - npml) iy_slab = npml + (j - (Ny - npml));
    if (iy_slab >= 0) {
        int pid = (i * (2 * npml) + iy_slab) * Nz + k;
        float p_ex = by_e[j] * psi_Ex_y[pid] + cy_e[j] * dHz_dy;
        float p_ez = by_e[j] * psi_Ez_y[pid] + cy_e[j] * dHx_dy;
        psi_Ex_y[pid] = p_ex;
        psi_Ez_y[pid] = p_ez;
        cx_ex += p_ex;
        cx_ez -= p_ez;
    }

    // Z-CPML for Ex, Ey
    int iz_slab = -1;
    if (k < npml) iz_slab = k;
    else if (k >= Nz - npml) iz_slab = npml + (k - (Nz - npml));
    if (iz_slab >= 0) {
        int pid = (i * Ny + j) * (2 * npml) + iz_slab;
        float p_ex = bz_e[k] * psi_Ex_z[pid] + cz_e[k] * dHy_dz;
        float p_ey = bz_e[k] * psi_Ey_z[pid] + cz_e[k] * dHx_dz;
        psi_Ex_z[pid] = p_ex;
        psi_Ey_z[pid] = p_ey;
        cx_ex -= p_ex;
        cx_ey += p_ey;
    }

    uint8_t mx = mat_ex[id];
    uint8_t my = mat_ey[id];
    uint8_t mz = mat_ez[id];

    // Note: PEC has Ca=0, Cb=0; port edges have mz==4 so update_E skips them and port_kernel updates them!
    if (mx != 2) Ex[id] = Ca_lut[mx] * Ex[id] + Cb_lut[mx] * cx_ex;
    else         Ex[id] = 0.0f;

    if (my != 2) Ey[id] = Ca_lut[my] * Ey[id] + Cb_lut[my] * cx_ey;
    else         Ey[id] = 0.0f;

    if (mz != 2 && mz != 4) Ez[id] = Ca_lut[mz] * Ez[id] + Cb_lut[mz] * cx_ez;
    else if (mz == 2)       Ez[id] = 0.0f;
}

// ============================================================
// Lumped Port Update + Voltage/Current Recorder Kernel
// Runs 1 thread per port (nports is small, 1..16)
// ============================================================
__global__ void update_ports_kernel(
    int step, int Nx, int Ny, int Nz,
    float dx, float dy, float dz, float dt,
    float eps_fr4, float sigma_fr4,
    int nports, const DevPort *ports,
    const float * __restrict__ Hx, const float * __restrict__ Hy, const float * __restrict__ Hz,
    float * __restrict__ Ez,
    float * __restrict__ port_V_out, // [nports * nsteps]
    float * __restrict__ port_I_out, // [nports * nsteps]
    int nsteps
) {
    int p = blockIdx.x * blockDim.x + threadIdx.x;
    if (p >= nports) return;

    DevPort P = ports[p];

    // Non-invasive traveling-wave V & I probes (types 4=Ix along +x, 5=Iy along +y)
    if (P.type == 4 || P.type == 5) {
        int ic = (P.i0 + P.i1) / 2;
        int jc = (P.j0 + P.j1) / 2;
        double V_sum = 0.0;
        for (int k = P.k0; k < P.k1; ++k) {
            V_sum += -(double)Ez[idx3(ic, jc, k, Ny, Nz)] * (double)dz;
        }
        double I_line = 0.0;
        int kf = P.k1;
        if (P.type == 4) {
            // Exact discrete Ampere loop enclosing x-directed strip at i = ic, j in [j0..j1], z = kf
            for (int j = P.j0; j <= P.j1; ++j) {
                I_line += ((double)Hy[idx3(ic, j, kf - 1, Ny, Nz)] - (double)Hy[idx3(ic, j, kf, Ny, Nz)]) * (double)dy;
            }
            I_line += ((double)Hz[idx3(ic, P.j1, kf, Ny, Nz)] - (double)Hz[idx3(ic, P.j0 - 1, kf, Ny, Nz)]) * (double)dz;
        } else {
            // Exact discrete Ampere loop enclosing y-directed strip at j = jc, i in [i0..i1], z = kf
            // Right-hand rule around +y: thumb +y -> fingers curl +z to +x:
            //   Top (kf): +Hx * dx; Bottom (kf-1): -Hx * dx; Left (i0-1): +Hz * dz; Right (i1): -Hz * dz
            for (int i = P.i0; i <= P.i1; ++i) {
                I_line += ((double)Hx[idx3(i, jc, kf, Ny, Nz)] - (double)Hx[idx3(i, jc, kf - 1, Ny, Nz)]) * (double)dx;
            }
            I_line += ((double)Hz[idx3(P.i0 - 1, jc, kf, Ny, Nz)] - (double)Hz[idx3(P.i1, jc, kf, Ny, Nz)]) * (double)dz;
        }
        port_V_out[p * nsteps + step] = (float)V_sum;
        port_I_out[p * nsteps + step] = (float)I_line;
        return;
    }

    float t_half = (step + 0.5f) * dt;
    float Vs = 0.0f;
    if (P.type == 1) {
        // Gaussian pulse: p1=amp, p2=t0, p3=tw
        float u = (t_half - P.p2) / P.p3;
        Vs = P.p1 * expf(-u * u);
    } else if (P.type == 2) {
        Vs = P.d_wave[step];
    }

    float v_cell = Vs * P.inv_Nz;
    float area = dx * dy;
    // Effective permittivity with optional shunt C_cell
    float eps_eff = eps_fr4 + (P.C_cell * dz / area);
    float sig_lump = (P.R_cell > 0.0f) ? (dz / (P.R_cell * area)) : 0.0f;
    float sig_tot = sigma_fr4 + sig_lump;
    float beta = 0.5f * dt * sig_tot / eps_eff;
    float Ca = (1.0f - beta) / (1.0f + beta);
    float Cb = (dt / eps_eff) / (1.0f + beta);
    float src_term = (P.R_cell > 0.0f) ? (v_cell / (P.R_cell * area)) : 0.0f;

    float inv_dx = 1.0f / dx;
    float inv_dy = 1.0f / dy;

    double V_sum = 0.0;
    for (int i = P.i0; i <= P.i1; ++i) {
        for (int j = P.j0; j <= P.j1; ++j) {
            for (int k = P.k0; k < P.k1; ++k) {
                int id = idx3(i, j, k, Ny, Nz);
                int id_im = id - Ny * Nz;
                int id_jm = id - Nz;
                float curlH_z = (Hy[id] - Hy[id_im]) * inv_dx - (Hx[id] - Hx[id_jm]) * inv_dy;
                float ez_new = Ca * Ez[id] + Cb * (curlH_z - src_term);
                Ez[id] = ez_new;
                V_sum += -(double)ez_new * (double)dz;
            }
        }
    }
    float Vp = (float)(V_sum * (double)P.inv_Ncol);

    // Measure total upward current via exact Ampere loop around port rectangle at mid-height k_mid
    int k_mid = (P.k0 + P.k1) / 2;
    double I_loop = 0.0;
    // Bottom edge (j = j0 - 1, moving +x): +Hx * dx
    for (int i = P.i0; i <= P.i1; ++i) {
        I_loop += (double)Hx[idx3(i, P.j0 - 1, k_mid, Ny, Nz)] * (double)dx;
        I_loop -= (double)Hx[idx3(i, P.j1,     k_mid, Ny, Nz)] * (double)dx;
    }
    // Right edge (i = i1, moving +y): +Hy * dy; Left edge (i = i0 - 1, moving -y): -Hy * dy
    for (int j = P.j0; j <= P.j1; ++j) {
        I_loop += (double)Hy[idx3(P.i1,     j, k_mid, Ny, Nz)] * (double)dy;
        I_loop -= (double)Hy[idx3(P.i0 - 1, j, k_mid, Ny, Nz)] * (double)dy;
    }

    port_V_out[p * nsteps + step] = Vp;
    port_I_out[p * nsteps + step] = (float)I_loop;
}

// ============================================================
// Peak Surface Return-Current & E-Field Envelope Tracker Kernel
// Computes:
//   - Peak |J_s| = sqrt(Hx^2 + Hy^2) right above B.Cu (k = k_bcu)
//   - Peak |E_z| inside substrate mid-plane (k = (k_bcu + k_fcu)/2)
//   - Peak |E_t| = sqrt(Ex^2 + Ey^2) on F.Cu plane (k = k_fcu)
// Also optional RMS accumulation!
// ============================================================
__global__ void record_maps_kernel(
    int Nx, int Ny, int Nz, int k_bcu, int k_fcu,
    const float * __restrict__ Ex, const float * __restrict__ Ey, const float * __restrict__ Ez,
    const float * __restrict__ Hx, const float * __restrict__ Hy,
    float * __restrict__ map_Js_peak,
    float * __restrict__ map_Js_rms2,
    float * __restrict__ map_Ez_peak,
    float * __restrict__ map_Et_peak
) {
    int j = blockIdx.x * blockDim.x + threadIdx.x;
    int i = blockIdx.y * blockDim.y + threadIdx.y;
    if (i < 1 || i >= Nx - 1 || j < 1 || j >= Ny - 1) return;

    int idx2 = i * Ny + j;
    // Surface current on top face of B.Cu (k = k_bcu): J_s = z_hat x H = (-Hy, Hx, 0)
    // Interpolate Hx and Hy to (i, j, k_bcu+0.5)
    int id_b = idx3(i, j, k_bcu, Ny, Nz);
    float hx = 0.5f * (Hx[id_b] + Hx[id_b - Nz]);
    float hy = 0.5f * (Hy[id_b] + Hy[id_b - Ny * Nz]);
    float js = sqrtf(hx * hx + hy * hy);
    if (js > map_Js_peak[idx2]) map_Js_peak[idx2] = js;
    map_Js_rms2[idx2] += js * js;

    // Mid-substrate Ez
    int k_mid = (k_bcu + k_fcu) / 2;
    float ez = fabsf(Ez[idx3(i, j, k_mid, Ny, Nz)]);
    if (ez > map_Ez_peak[idx2]) map_Ez_peak[idx2] = ez;

    // F.Cu tangential E
    int id_f = idx3(i, j, k_fcu, Ny, Nz);
    float ex = 0.5f * (Ex[id_f] + Ex[id_f - Ny * Nz]);
    float ey = 0.5f * (Ey[id_f] + Ey[id_f - Nz]);
    float et = sqrtf(ex * ex + ey * ey);
    if (et > map_Et_peak[idx2]) map_Et_peak[idx2] = et;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "Usage: %s <config.bin> <out_dir>\n", argv[0]);
        return 1;
    }
    const char *cfg_path = argv[1];
    const char *out_dir  = argv[2];

    FILE *fp = fopen(cfg_path, "rb");
    if (!fp) { perror("fopen config"); return 1; }

    int32_t ihdr[10];
    double  dhdr[6];
    if (fread(ihdr, sizeof(int32_t), 10, fp) != 10) { fprintf(stderr, "Bad int header\n"); return 1; }
    if (fread(dhdr, sizeof(double), 6, fp) != 6)    { fprintf(stderr, "Bad dbl header\n"); return 1; }

    int Nx = ihdr[0], Ny = ihdr[1], Nz = ihdr[2];
    int nsteps = ihdr[3], npml = ihdr[4], nports = ihdr[5];
    int record_maps = ihdr[6];
    int k_bcu = ihdr[8], k_fcu = ihdr[9];

    double dx = dhdr[0], dy = dhdr[1], dz = dhdr[2], dt = dhdr[3];
    double eps_r_fr4 = dhdr[4], sigma_fr4 = dhdr[5];

    size_t Ntot = (size_t)Nx * Ny * Nz;
    std::vector<uint8_t> h_mat_ez(Ntot), h_mat_ex(Ntot), h_mat_ey(Ntot);
    if (fread(h_mat_ez.data(), 1, Ntot, fp) != Ntot) { fprintf(stderr, "Bad mat_ez\n"); return 1; }
    if (fread(h_mat_ex.data(), 1, Ntot, fp) != Ntot) { fprintf(stderr, "Bad mat_ex\n"); return 1; }
    if (fread(h_mat_ey.data(), 1, Ntot, fp) != Ntot) { fprintf(stderr, "Bad mat_ey\n"); return 1; }

    std::vector<PortSpec> ports(nports);
    for (int p = 0; p < nports; ++p) {
        int32_t pi[7];
        double  pd[5];
        if (fread(pi, sizeof(int32_t), 7, fp) != 7) { fprintf(stderr, "Bad port int\n"); return 1; }
        if (fread(pd, sizeof(double),  5, fp) != 5) { fprintf(stderr, "Bad port dbl\n"); return 1; }
        ports[p].type = pi[0];
        ports[p].i0 = pi[1]; ports[p].i1 = pi[2];
        ports[p].j0 = pi[3]; ports[p].j1 = pi[4];
        ports[p].k0 = pi[5]; ports[p].k1 = pi[6];
        ports[p].R_tot = pd[0]; ports[p].C_tot = pd[1];
        ports[p].p1 = pd[2]; ports[p].p2 = pd[3]; ports[p].p3 = pd[4];
        if (ports[p].type == 2) {
            ports[p].wave.resize(nsteps);
            if (fread(ports[p].wave.data(), sizeof(float), nsteps, fp) != (size_t)nsteps) {
                fprintf(stderr, "Bad port wave\n"); return 1;
            }
        }
        // Mark active/resistive port Ez edges with mat_ez = 4 (non-invasive probes 4/5 leave mesh untouched!)
        if (ports[p].type < 4) {
            for (int i = ports[p].i0; i <= ports[p].i1; ++i)
                for (int j = ports[p].j0; j <= ports[p].j1; ++j)
                    for (int k = ports[p].k0; k < ports[p].k1; ++k)
                        h_mat_ez[idx3(i, j, k, Ny, Nz)] = 4;
        }
    }
    fclose(fp);

    printf("[FDTD-CUDA] Grid=%dx%dx%d (%.2fM cells), dx=%.4fmm dy=%.4fmm dz=%.4fmm, dt=%.4fps, steps=%d, ports=%d\n",
           Nx, Ny, Nz, Ntot / 1e6, dx*1e3, dy*1e3, dz*1e3, dt*1e12, nsteps, nports);

    // Material LUT: 0=air, 1=FR4, 2=PEC, 3=FR4/air interface average
    float h_Ca[4], h_Cb[4];
    auto set_mat = [&](int idx, double er, double sig) {
        double eps = EPS0 * er;
        double b = 0.5 * dt * sig / eps;
        h_Ca[idx] = (float)((1.0 - b) / (1.0 + b));
        h_Cb[idx] = (float)((dt / eps) / (1.0 + b));
    };
    set_mat(0, 1.0, 0.0);
    set_mat(1, eps_r_fr4, sigma_fr4);
    h_Ca[2] = 0.0f; h_Cb[2] = 0.0f;
    set_mat(3, 0.5 * (1.0 + eps_r_fr4), 0.5 * sigma_fr4);

    // CPML coefficients (use average eps_eff = 2.0 on x/y where FR4 extends into PML, 1.0 on z)
    std::vector<float> bx_e, cx_e, ikx_e, bx_h, cx_h, ikx_h;
    std::vector<float> by_e, cy_e, iky_e, by_h, cy_h, iky_h;
    std::vector<float> bz_e, cz_e, ikz_e, bz_h, cz_h, ikz_h;
    make_cpml_1d(Nx, npml, dx, dt, 2.5, bx_e, cx_e, ikx_e, bx_h, cx_h, ikx_h);
    make_cpml_1d(Ny, npml, dy, dt, 2.5, by_e, cy_e, iky_e, by_h, cy_h, iky_h);
    make_cpml_1d(Nz, npml, dz, dt, 1.0, bz_e, cz_e, ikz_e, bz_h, cz_h, ikz_h);

    // Allocate GPU arrays
    float *d_Ex, *d_Ey, *d_Ez, *d_Hx, *d_Hy, *d_Hz;
    uint8_t *d_mat_ex, *d_mat_ey, *d_mat_ez;
    float *d_Ca, *d_Cb;
    CUDA_CHECK(cudaMalloc(&d_Ex, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&d_Ey, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&d_Ez, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&d_Hx, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&d_Hy, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&d_Hz, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMemset(d_Ex, 0, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMemset(d_Ey, 0, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMemset(d_Ez, 0, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMemset(d_Hx, 0, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMemset(d_Hy, 0, Ntot * sizeof(float)));
    CUDA_CHECK(cudaMemset(d_Hz, 0, Ntot * sizeof(float)));

    CUDA_CHECK(cudaMalloc(&d_mat_ex, Ntot));
    CUDA_CHECK(cudaMalloc(&d_mat_ey, Ntot));
    CUDA_CHECK(cudaMalloc(&d_mat_ez, Ntot));
    CUDA_CHECK(cudaMemcpy(d_mat_ex, h_mat_ex.data(), Ntot, cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_mat_ey, h_mat_ey.data(), Ntot, cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_mat_ez, h_mat_ez.data(), Ntot, cudaMemcpyHostToDevice));

    CUDA_CHECK(cudaMalloc(&d_Ca, 4 * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&d_Cb, 4 * sizeof(float)));
    CUDA_CHECK(cudaMemcpy(d_Ca, h_Ca, 4 * sizeof(float), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_Cb, h_Cb, 4 * sizeof(float), cudaMemcpyHostToDevice));

    auto alloc_copy = [](const std::vector<float> &v) {
        float *p = nullptr;
        CUDA_CHECK(cudaMalloc(&p, v.size() * sizeof(float)));
        CUDA_CHECK(cudaMemcpy(p, v.data(), v.size() * sizeof(float), cudaMemcpyHostToDevice));
        return p;
    };
    float *d_bx_e = alloc_copy(bx_e), *d_cx_e = alloc_copy(cx_e), *d_ikx_e = alloc_copy(ikx_e);
    float *d_bx_h = alloc_copy(bx_h), *d_cx_h = alloc_copy(cx_h), *d_ikx_h = alloc_copy(ikx_h);
    float *d_by_e = alloc_copy(by_e), *d_cy_e = alloc_copy(cy_e), *d_iky_e = alloc_copy(iky_e);
    float *d_by_h = alloc_copy(by_h), *d_cy_h = alloc_copy(cy_h), *d_iky_h = alloc_copy(iky_h);
    float *d_bz_e = alloc_copy(bz_e), *d_cz_e = alloc_copy(cz_e), *d_ikz_e = alloc_copy(ikz_e);
    float *d_bz_h = alloc_copy(bz_h), *d_cz_h = alloc_copy(cz_h), *d_ikz_h = alloc_copy(ikz_h);

    auto alloc_zero = [](size_t n) {
        float *p = nullptr;
        CUDA_CHECK(cudaMalloc(&p, n * sizeof(float)));
        CUDA_CHECK(cudaMemset(p, 0, n * sizeof(float)));
        return p;
    };
    size_t sx = (size_t)(2 * npml) * Ny * Nz;
    size_t sy = (size_t)Nx * (2 * npml) * Nz;
    size_t sz = (size_t)Nx * Ny * (2 * npml);
    float *d_psi_Hy_x = alloc_zero(sx), *d_psi_Hz_x = alloc_zero(sx);
    float *d_psi_Ey_x = alloc_zero(sx), *d_psi_Ez_x = alloc_zero(sx);
    float *d_psi_Hx_y = alloc_zero(sy), *d_psi_Hz_y = alloc_zero(sy);
    float *d_psi_Ex_y = alloc_zero(sy), *d_psi_Ez_y = alloc_zero(sy);
    float *d_psi_Hx_z = alloc_zero(sz), *d_psi_Hy_z = alloc_zero(sz);
    float *d_psi_Ex_z = alloc_zero(sz), *d_psi_Ey_z = alloc_zero(sz);

    // Ports setup
    std::vector<DevPort> h_dports(nports);
    std::vector<float*> wave_ptrs;
    for (int p = 0; p < nports; ++p) {
        DevPort dp{};
        dp.type = ports[p].type;
        dp.i0 = ports[p].i0; dp.i1 = ports[p].i1;
        dp.j0 = ports[p].j0; dp.j1 = ports[p].j1;
        dp.k0 = ports[p].k0; dp.k1 = ports[p].k1;
        int nzp = dp.k1 - dp.k0;
        int ncol = (dp.i1 - dp.i0 + 1) * (dp.j1 - dp.j0 + 1);
        dp.inv_Nz = 1.0f / (float)nzp;
        dp.inv_Ncol = 1.0f / (float)ncol;
        dp.R_cell = (ports[p].R_tot > 0.0) ? (float)(ports[p].R_tot * ncol / nzp) : 0.0f;
        dp.C_cell = (ports[p].C_tot > 0.0) ? (float)(ports[p].C_tot * nzp / ncol) : 0.0f;
        dp.p1 = (float)ports[p].p1; dp.p2 = (float)ports[p].p2; dp.p3 = (float)ports[p].p3;
        dp.d_wave = nullptr;
        if (dp.type == 2) {
            dp.d_wave = alloc_copy(ports[p].wave);
            wave_ptrs.push_back(dp.d_wave);
        }
        h_dports[p] = dp;
    }
    DevPort *d_ports = nullptr;
    CUDA_CHECK(cudaMalloc(&d_ports, nports * sizeof(DevPort)));
    CUDA_CHECK(cudaMemcpy(d_ports, h_dports.data(), nports * sizeof(DevPort), cudaMemcpyHostToDevice));

    float *d_port_V = alloc_zero((size_t)nports * nsteps);
    float *d_port_I = alloc_zero((size_t)nports * nsteps);

    size_t N2 = (size_t)Nx * Ny;
    float *d_Js_peak = alloc_zero(N2), *d_Js_rms2 = alloc_zero(N2);
    float *d_Ez_peak = alloc_zero(N2), *d_Et_peak = alloc_zero(N2);

    dim3 blk(8, 8, 4);
    dim3 grd((Nz + blk.x - 1) / blk.x, (Ny + blk.y - 1) / blk.y, (Nx + blk.z - 1) / blk.z);
    dim3 blk2(16, 16);
    dim3 grd2((Ny + blk2.x - 1) / blk2.x, (Nx + blk2.y - 1) / blk2.y);

    float inv_dx = (float)(1.0 / dx), inv_dy = (float)(1.0 / dy), inv_dz = (float)(1.0 / dz);
    float dt_mu = (float)(dt / MU0);
    float eps_fr4 = (float)(EPS0 * eps_r_fr4);

    cudaEvent_t ev0, ev1;
    cudaEventCreate(&ev0); cudaEventCreate(&ev1);
    cudaEventRecord(ev0);

    for (int n = 0; n < nsteps; ++n) {
        update_H_kernel<<<grd, blk>>>(
            Nx, Ny, Nz, npml,
            dt_mu * inv_dx, dt_mu * inv_dy, dt_mu * inv_dz,
            inv_dx, inv_dy, inv_dz, dt_mu,
            d_Ex, d_Ey, d_Ez, d_Hx, d_Hy, d_Hz,
            d_bx_h, d_cx_h, d_ikx_h, d_by_h, d_cy_h, d_iky_h, d_bz_h, d_cz_h, d_ikz_h,
            d_psi_Hy_x, d_psi_Hz_x, d_psi_Hx_y, d_psi_Hz_y, d_psi_Hx_z, d_psi_Hy_z
        );

        update_E_kernel<<<grd, blk>>>(
            Nx, Ny, Nz, npml,
            inv_dx, inv_dy, inv_dz,
            d_Ca, d_Cb,
            d_mat_ex, d_mat_ey, d_mat_ez,
            d_Hx, d_Hy, d_Hz, d_Ex, d_Ey, d_Ez,
            d_bx_e, d_cx_e, d_ikx_e, d_by_e, d_cy_e, d_iky_e, d_bz_e, d_cz_e, d_ikz_e,
            d_psi_Ey_x, d_psi_Ez_x, d_psi_Ex_y, d_psi_Ez_y, d_psi_Ex_z, d_psi_Ey_z
        );

        update_ports_kernel<<<(nports + 31) / 32, 32>>>(
            n, Nx, Ny, Nz, (float)dx, (float)dy, (float)dz, (float)dt,
            eps_fr4, (float)sigma_fr4,
            nports, d_ports, d_Hx, d_Hy, d_Hz, d_Ez,
            d_port_V, d_port_I, nsteps
        );

        if (record_maps && (n % 4 == 0)) {
            record_maps_kernel<<<grd2, blk2>>>(
                Nx, Ny, Nz, k_bcu, k_fcu,
                d_Ex, d_Ey, d_Ez, d_Hx, d_Hy,
                d_Js_peak, d_Js_rms2, d_Ez_peak, d_Et_peak
            );
        }
    }

    cudaEventRecord(ev1);
    CUDA_CHECK(cudaEventSynchronize(ev1));
    float ms = 0.0f;
    cudaEventElapsedTime(&ms, ev0, ev1);
    double mcells_s = ((double)Ntot * nsteps) / (ms * 1e3);
    printf("[FDTD-CUDA] Completed %d steps in %.2f s (%.1f Mcells/s)\n", nsteps, ms / 1e3, mcells_s);

    // Copy port V/I back and write binary outputs
    std::vector<float> h_port_V((size_t)nports * nsteps), h_port_I((size_t)nports * nsteps);
    CUDA_CHECK(cudaMemcpy(h_port_V.data(), d_port_V, h_port_V.size() * sizeof(float), cudaMemcpyDeviceToHost));
    CUDA_CHECK(cudaMemcpy(h_port_I.data(), d_port_I, h_port_I.size() * sizeof(float), cudaMemcpyDeviceToHost));

    auto write_bin = [&](const std::string &name, const void *ptr, size_t nbytes) {
        std::string path = std::string(out_dir) + "/" + name;
        FILE *f = fopen(path.c_str(), "wb");
        if (!f) { perror(path.c_str()); exit(1); }
        fwrite(ptr, 1, nbytes, f);
        fclose(f);
    };
    write_bin("port_V.bin", h_port_V.data(), h_port_V.size() * sizeof(float));
    write_bin("port_I.bin", h_port_I.data(), h_port_I.size() * sizeof(float));

    if (record_maps) {
        std::vector<float> h_Js_peak(N2), h_Js_rms2(N2), h_Ez_peak(N2), h_Et_peak(N2);
        CUDA_CHECK(cudaMemcpy(h_Js_peak.data(), d_Js_peak, N2 * sizeof(float), cudaMemcpyDeviceToHost));
        CUDA_CHECK(cudaMemcpy(h_Js_rms2.data(), d_Js_rms2, N2 * sizeof(float), cudaMemcpyDeviceToHost));
        CUDA_CHECK(cudaMemcpy(h_Ez_peak.data(), d_Ez_peak, N2 * sizeof(float), cudaMemcpyDeviceToHost));
        CUDA_CHECK(cudaMemcpy(h_Et_peak.data(), d_Et_peak, N2 * sizeof(float), cudaMemcpyDeviceToHost));
        int nrec = (nsteps + 3) / 4;
        for (size_t q = 0; q < N2; ++q) h_Js_rms2[q] = sqrtf(h_Js_rms2[q] / (float)nrec);
        write_bin("map_Js_peak.bin", h_Js_peak.data(), N2 * sizeof(float));
        write_bin("map_Js_rms.bin",  h_Js_rms2.data(), N2 * sizeof(float));
        write_bin("map_Ez_peak.bin", h_Ez_peak.data(), N2 * sizeof(float));
        write_bin("map_Et_peak.bin", h_Et_peak.data(), N2 * sizeof(float));
    }

    // Free memory
    cudaFree(d_Ex); cudaFree(d_Ey); cudaFree(d_Ez);
    cudaFree(d_Hx); cudaFree(d_Hy); cudaFree(d_Hz);
    cudaFree(d_mat_ex); cudaFree(d_mat_ey); cudaFree(d_mat_ez);
    cudaFree(d_Ca); cudaFree(d_Cb);
    cudaFree(d_bx_e); cudaFree(d_cx_e); cudaFree(d_ikx_e);
    cudaFree(d_bx_h); cudaFree(d_cx_h); cudaFree(d_ikx_h);
    cudaFree(d_by_e); cudaFree(d_cy_e); cudaFree(d_iky_e);
    cudaFree(d_by_h); cudaFree(d_cy_h); cudaFree(d_iky_h);
    cudaFree(d_bz_e); cudaFree(d_cz_e); cudaFree(d_ikz_e);
    cudaFree(d_bz_h); cudaFree(d_cz_h); cudaFree(d_ikz_h);
    cudaFree(d_psi_Hy_x); cudaFree(d_psi_Hz_x); cudaFree(d_psi_Ey_x); cudaFree(d_psi_Ez_x);
    cudaFree(d_psi_Hx_y); cudaFree(d_psi_Hz_y); cudaFree(d_psi_Ex_y); cudaFree(d_psi_Ez_y);
    cudaFree(d_psi_Hx_z); cudaFree(d_psi_Hy_z); cudaFree(d_psi_Ex_z); cudaFree(d_psi_Ey_z);
    for (auto *wp : wave_ptrs) cudaFree(wp);
    cudaFree(d_ports); cudaFree(d_port_V); cudaFree(d_port_I);
    cudaFree(d_Js_peak); cudaFree(d_Js_rms2); cudaFree(d_Ez_peak); cudaFree(d_Et_peak);
    return 0;
}

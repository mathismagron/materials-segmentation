set -e
V=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -1); echo pilote $V; D=/vol/optix/$V
if [ ! -f $D/ok ]; then mkdir -p $D /tmp/x; cd /tmp/x
 for u in https://us.download.nvidia.com/tesla/$V/NVIDIA-Linux-x86_64-$V.run https://us.download.nvidia.com/XFree86/Linux-x86_64/$V/NVIDIA-Linux-x86_64-$V.run https://download.nvidia.com/XFree86/Linux-x86_64/$V/NVIDIA-Linux-x86_64-$V.run; do curl -sfL -o p.run $u && { echo $u; break; } || true; done
 ls -la p.run; sh p.run -x --target p > /dev/null; ls p | grep -i "optix\|rtcore\|ptxjit\|gpucomp"; cp p/libnvoptix.so.$V p/libnvidia-rtcore.so.$V p/libnvidia-ptxjitcompiler.so.$V p/nvoptix.bin $D/; cp p/libnvidia-gpucomp.so.$V $D/ 2>/dev/null || true; touch $D/ok; cd - >/dev/null; fi
mkdir -p /opt/optix; cp $D/* /opt/optix/; cd /opt/optix; for f in *.so.$V; do ln -sf $f ${f%.$V}.1; ln -sf $f ${f%.$V}; cp -n $f /usr/lib/x86_64-linux-gnu/ 2>/dev/null || true; done; mkdir -p /usr/share/nvidia; cp nvoptix.bin /usr/share/nvidia/
cd /app/methode-affinite-contexte

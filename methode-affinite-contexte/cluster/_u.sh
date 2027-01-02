R=https://huggingface.co/datasets/Xelema/materials-segmentation/resolve/main; S=/vol/s; mkdir -p $S/glb $S/pieces $S/chaussures $S/chaussures_vraies
curl -sfL $R/surface-e085/modeles/decoupes_modeles.json -o $S/glb/modeles.json; curl -sfL $R/surface-e085/modeles/pieces_modeles.json -o $S/pieces/modeles.json
[ -f /vol/ok_ch ] || { curl -sfL --retry 5 $R/simulateur-e076/chaussures/cache.tar.zst | tar --zstd -xf - -C $S/chaussures && touch /vol/ok_ch; }
[ -f /vol/ok_vr ] || { curl -sfL --retry 5 $R/simulateur-e076/chaussures_texverse/cache.tar.zst | tar --zstd -xf - -C $S/chaussures_vraies && curl -sfL $R/simulateur-e076/chaussures_texverse/modeles.json -o $S/chaussures_vraies/modeles.json && touch /vol/ok_vr; }
ls $S/chaussures | head -3; ls $S/chaussures_vraies | head -3; ls -la $S/glb $S/pieces

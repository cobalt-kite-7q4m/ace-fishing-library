/* Same-scene particle quads for all nine effect fish. Every source shader pass
 * supplies its own blend, cull and depth state, including black alpha smoke.
 * Constructors come from the viewer's exact bundled THREE instance.
 */
export async function createDepthRenderer(scene) {
  const tag = document.querySelector('script[type="module"][src*="model-viewer.min.js"]');
  const E = await import(tag ? tag.src : new URL('../model-viewer.min.js', import.meta.url).href);
  if (!E.FXShaderMaterial) throw new Error('The matching model-viewer FX exports are missing');
  const batches = new Map();
  const textureIds = new WeakMap(); let nextTextureId=0;
  const blendFactor={0:200,1:201,2:208,3:202,4:209,5:204,6:203,7:206,8:207,9:210,10:205};
  const depthFunc={1:0,2:2,3:4,4:3,5:6,6:7,7:5,8:1};

  function allocate(batch, capacity) {
    if (batch.mesh.geometry) batch.mesh.geometry.dispose();
    const g = new E.FXBufferGeometry();
    batch.positions = new Float32Array(capacity * 18);
    batch.uvs = new Float32Array(capacity * 12);
    batch.alphas = new Float32Array(capacity * 6);
    batch.colors = new Float32Array(capacity * 18);
    g.setAttribute('position', new E.FXBufferAttribute(batch.positions, 3).setUsage(35048));
    g.setAttribute('uv', new E.FXBufferAttribute(batch.uvs, 2).setUsage(35048));
    g.setAttribute('fxAlpha', new E.FXBufferAttribute(batch.alphas, 1).setUsage(35048));
    g.setAttribute('fxColor', new E.FXBufferAttribute(batch.colors, 3).setUsage(35048));
    batch.mesh.geometry = g;
    batch.capacity = capacity;
  }

  function make(sprite, pass, key) {
    const texture = new E.CanvasTexture(sprite);
    texture.colorSpace = 'srgb';
    const material = new E.FXShaderMaterial({
      uniforms: { fxMap: { value: texture } },
      vertexShader: `attribute float fxAlpha; attribute vec3 fxColor;
        varying vec2 vFXUV; varying float vFXAlpha; varying vec3 vFXColor;
        void main(){ vFXUV=uv; vFXAlpha=fxAlpha; vFXColor=fxColor;
          gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0); }`,
      fragmentShader: `uniform sampler2D fxMap;
        varying vec2 vFXUV; varying float vFXAlpha; varying vec3 vFXColor;
        void main(){ gl_FragColor=texture2D(fxMap,vFXUV);
          gl_FragColor.a*=vFXAlpha;
          gl_FragColor.rgb*=vFXColor;
          #include <colorspace_fragment>
        }`,
      transparent: true, blending: 5, side: ({0:2,1:1,2:0})[pass.cull],
      blendSrc: blendFactor[pass.src], blendDst: blendFactor[pass.dst], blendEquation:100+pass.op,
      depthFunc:depthFunc[pass.zTest]??3,depthTest:pass.zTest!==0,depthWrite:!!pass.zWrite,toneMapped:false,
    });
    const mesh = new E.FXMesh(new E.FXBufferGeometry(), material);
    mesh.name = 'acefishing_particle_depth';
    mesh.frustumCulled = false;
    mesh.castShadow = false;
    mesh.receiveShadow = false;
    mesh.userData.acefishingFX = true;
    scene.add(mesh);
    const batch = { mesh, texture, capacity: 0 };
    allocate(batch, 64);
    batches.set(key, batch);
    return batch;
  }

  function update(items) {
    const groups = new Map();
    for (const item of items) {
      if(!textureIds.has(item.sprite))textureIds.set(item.sprite,nextTextureId++);
      const key=textureIds.get(item.sprite)+'|'+JSON.stringify(item.pass);
      let group = groups.get(key);
      if (!group) { group = []; groups.set(key, group); }
      group.push(item);
    }
    for (const batch of batches.values()) batch.mesh.visible = false;
    for (const [key, group] of groups) {
      const b = batches.get(key) || make(group[0].sprite,group[0].pass,key);
      if (group.length > b.capacity) allocate(b, Math.max(group.length, b.capacity * 2));
      let p = 0, u = 0, a = 0, c = 0;
      for (const it of group) {
        const corners = [[-1,-1],[1,-1],[1,1],[-1,1]].map(([x,y]) =>
          it.world.map((v,i) => v + x*it.axisX[i] + y*it.axisY[i]));
        const [nx,ny] = it.sheet || [1,1];
        const col = it.frame % nx, row = Math.floor(it.frame / nx);
        const uv = [[col/nx,1-(row+1)/ny],[(col+1)/nx,1-(row+1)/ny],
                    [(col+1)/nx,1-row/ny],[col/nx,1-row/ny]];
        for (const index of [0,1,2,0,2,3]) {
          b.positions.set(corners[index],p); p+=3;
          b.uvs.set(uv[index],u); u+=2;
          b.alphas[a++] = it.alpha;
          b.colors.set(it.color||[1,1,1],c);c+=3;
        }
      }
      b.mesh.geometry.setDrawRange(0, group.length * 6);
      for (const attribute of Object.values(b.mesh.geometry.attributes)) attribute.needsUpdate = true;
      b.mesh.visible = true;
    }
    scene.queueRender();
  }

  function dispose() {
    for (const b of batches.values()) {
      scene.remove(b.mesh);
      b.mesh.geometry.dispose(); b.mesh.material.dispose(); b.texture.dispose();
    }
    batches.clear();
    scene.queueRender();
  }
  return { update, dispose };
}

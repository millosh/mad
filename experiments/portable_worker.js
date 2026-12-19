// One fixed interpreter. A module supplies only bounded integer parameters.
onmessage = ({data: m}) => {
    if (m.program !== "affine8" || m.fuel < 1 || m.fuel > 3) throw Error("manifest");
    const next = {...m, fuel:m.fuel-1, number:m.number+1,
                  state:(m.a*m.state + m.b) & 255};
    if (m.fuel === 3) {
        const child = new Worker(self.location.href);
        child.onmessage = e => { postMessage(e.data); close(); };
        child.onerror = e => { throw Error(e.message); };
        child.postMessage(next);
    } else {
        // The host grants a single return to a native process.
        postMessage(next);
        close();
    }
};

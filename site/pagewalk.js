"use strict";

// The guest's page tables, read only: no change to the TLB, the accessed
// bits or CR2. (Its own module: stepbase.js uses it, and cpustate.js, where
// it was, imports modules that import the stepper.)

// Guest physical memory as 32-bit little-endian reads (null past RAM).
function phys32(cpu, a) {
	a >>>= 0;
	const m = cpu.mem8;
	if (a + 4 > m.length)
		return null;
	return (m[a] | m[a + 1] << 8 | m[a + 2] << 16 | m[a + 3] << 24) >>> 0;
}

// Linear -> physical through the current page tables (non-PAE 2-level
// with 4 MiB pages when CR4.PSE, or PAE 3-level). Returns the steps (each
// level's entry address, value and flags) and the physical address or
// null when not present.
function pageWalk(cpu, lin) {
	lin >>>= 0;
	const cr0 = cpu.cr[0] >>> 0, cr3 = cpu.cr[3] >>> 0, cr4 = cpu.cr[4] >>> 0;
	if (!(cr0 & 0x80000000))
		return { phys: lin, steps: [], note: "paging off (CR0.PG = 0): linear = physical" };
	const steps = [];
	const flags = (e, big) => ["P", "RW", "US", "PWT", "PCD", "A", "D", big ? "PS" : "PAT", "G"].filter((_, i) => e & (1 << i)).join(" ");
	if (cr4 & 0x20) { // PAE: CR3 -> 4 PDPTEs -> PD -> PT (64-bit entries, low 32 bits read)
		const pdpteA = (cr3 & ~0x1f) + ((lin >>> 30) & 3) * 8;
		const pdpte = phys32(cpu, pdpteA);
		steps.push({ level: "PDPTE", addr: pdpteA, value: pdpte, flags: pdpte === null ? "" : flags(pdpte, false) });
		if (pdpte === null || !(pdpte & 1))
			return { phys: null, steps };
		const pdeA = (pdpte & ~0xfff) + ((lin >>> 21) & 0x1ff) * 8;
		const pde = phys32(cpu, pdeA);
		steps.push({ level: "PDE", addr: pdeA, value: pde, flags: pde === null ? "" : flags(pde, true) });
		if (pde === null || !(pde & 1))
			return { phys: null, steps };
		if (pde & 0x80)
			return { phys: ((pde & 0xffe00000) | (lin & 0x1fffff)) >>> 0, steps, page: "2 MiB" };
		const pteA = (pde & ~0xfff) + ((lin >>> 12) & 0x1ff) * 8;
		const pte = phys32(cpu, pteA);
		steps.push({ level: "PTE", addr: pteA, value: pte, flags: pte === null ? "" : flags(pte, false) });
		if (pte === null || !(pte & 1))
			return { phys: null, steps };
		return { phys: ((pte & ~0xfff) | (lin & 0xfff)) >>> 0, steps, page: "4 KiB" };
	}
	const pdeA = (cr3 & ~0xfff) + (lin >>> 22) * 4;
	const pde = phys32(cpu, pdeA);
	steps.push({ level: "PDE", addr: pdeA, value: pde, flags: pde === null ? "" : flags(pde, true) });
	if (pde === null || !(pde & 1))
		return { phys: null, steps };
	if ((pde & 0x80) && (cr4 & 0x10))
		return { phys: ((pde & 0xffc00000) | (lin & 0x3fffff)) >>> 0, steps, page: "4 MiB" };
	const pteA = (pde & ~0xfff) + ((lin >>> 12) & 0x3ff) * 4;
	const pte = phys32(cpu, pteA);
	steps.push({ level: "PTE", addr: pteA, value: pte, flags: pte === null ? "" : flags(pte, false) });
	if (pte === null || !(pte & 1))
		return { phys: null, steps };
	return { phys: ((pte & ~0xfff) | (lin & 0xfff)) >>> 0, steps, page: "4 KiB" };
}

export { phys32, pageWalk };

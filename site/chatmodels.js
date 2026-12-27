// The AI chat's Model field (C2c): a combobox. The operator: the field said
// "13 models: pick one in the Model field" but showed no list (a datalist
// shows nothing until one types, and some browsers not even then). Now a
// click on the field or on its arrow button lists every model the service
// gave (asking the service first when the list is not loaded yet), typing
// filters the list, and any id may still be typed: what the field holds is
// the model used, listed or not.
//
// Keys (the ARIA combobox pattern): Down opens the list or moves down, Up
// moves up, Enter picks the marked model, Esc closes the list (and only
// the list), Tab leaves. A pointer picks with a click.

function modelPicker(React, chat) {
	const h = React.createElement;
	const { useState, useEffect, useRef } = React;

	return function ModelField({ svc, models, loading }) {
		const [open, setOpen] = useState(false), [typed, setTyped] = useState(false), [active, setActive] = useState(-1);
		const listRef = useRef(null);
		const q = svc.model.trim().toLowerCase();
		const shown = typed && q ? models.filter((id) => id.toLowerCase().includes(q)) : models;
		useEffect(() => {
			const el = listRef.current && active >= 0 ? listRef.current.children[active] : null;
			if (el && el.scrollIntoView)
				el.scrollIntoView({ block: "nearest" });
		}, [active, open]);
		const show = () => {
			setOpen(true);
			setTyped(false);
			setActive(Math.max(0, models.indexOf(svc.model)));
			if (!models.length && !loading && svc.url)
				chat.loadModels();
		};
		const pick = (id) => {
			chat.setField("model", id);
			setOpen(false);
			setActive(-1);
		};
		const onKey = (ev) => {
			if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
				ev.preventDefault();
				if (!open)
					return show();
				const n = shown.length;
				if (n)
					setActive((a) => (ev.key === "ArrowDown" ? (a + 1) % n : (a - 1 + n) % n));
			} else if (ev.key === "Enter" && open) {
				ev.preventDefault();
				if (active >= 0 && active < shown.length)
					pick(shown[active]);
				else
					setOpen(false);
			} else if (ev.key === "Escape" && open) {
				ev.preventDefault();
				ev.stopPropagation();
				setOpen(false);
			}
		};
		const note = loading ? "Asking " + svc.preset.name + " for its models..." : !models.length ? (svc.url ? "No list yet: " +
			"Load models asks the service, or type the model's id." : "Type the model's id.") : !shown.length ?
			"No listed model has \"" + svc.model.trim() + "\": the id is used as typed." : "";
		return h("span", { className: "chatcombo" },
			h("input", { id: "chat_model", role: "combobox", "aria-expanded": open ? "true" : "false", "aria-controls": "chat_models",
				"aria-autocomplete": "list", "aria-activedescendant": open && active >= 0 && active < shown.length ? "chat_model_" + active : undefined,
				value: svc.model, autoComplete: "off", spellCheck: false, autoCapitalize: "none", placeholder: "a model id: click for the list",
				onClick: () => (open ? null : show()), onKeyDown: onKey, onBlur: () => setOpen(false),
				onChange: (ev) => {
					chat.setField("model", ev.target.value);
					setOpen(true);
					setTyped(true);
					setActive(-1);
				} }),
			h("button", { id: "chat_model_list", type: "button", tabIndex: -1, "aria-label": "List the models", title: "List the models",
				onMouseDown: (ev) => ev.preventDefault(), onClick: () => {
					if (open)
						setOpen(false);
					else {
						show();
						document.getElementById("chat_model").focus();
					}
				} }, "\u25be"),
			h("ul", { id: "chat_models", ref: listRef, role: "listbox", "aria-label": "Models of " + svc.preset.name, className: "chatlist",
				hidden: !open, "data-count": String(shown.length) },
			shown.map((id, i) => h("li", { key: id, id: "chat_model_" + i, role: "option", "aria-selected": i === active ? "true" : "false",
				"data-value": id, className: id === svc.model ? "chatcur" : null, onMouseDown: (ev) => ev.preventDefault(),
				onClick: () => pick(id) }, id)),
			note ? h("li", { className: "chatlistnote", role: "presentation" }, note) : null));
	};
}

export { modelPicker };

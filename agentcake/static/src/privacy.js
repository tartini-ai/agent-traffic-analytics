// AgentCake page script, part: what never leaves the page, in the replay and in the input records.
//
// rrweb is told what to mask and what not to record (replay.js), but it goes by rules of its own, narrower than what
// PRIVACY.md promises. So each of its events passes through C.kept(), which takes out or masks the rest:
// - what a private element shows in another tree than its own (a component's shadow root, a frame of the same site,
//   the slot a component shows an element in), what changes in an element from when it is made private, and a private
//   form whose fields have the names of an element's own properties;
// - what a field holds whatever its type (rrweb knows no hidden field and no file's name), what it held before it was
//   emptied, and a custom element's value;
// - of what stands in an element the visitor edits, all but how it looks: the address of a link, a pasted picture;
// - the source of a page where the tag that shows it holds it (srcdoc, or the data: address of a frame, an object or an
//   embed), private parts and all: what such a frame shows is told as any other's is;
// - what stands in a noscript or a script element, and a comment: source too, which no page with cake.js shows;
// - what the attributes hold for the page's scripts: data as JSON (a framework's state, with what the visitor typed in
//   it), HTML, code, files to download and tokens; and a meta element's content, where sites put a token too;
// - a secret in the page's own address, or in that of a link, a form or a frame: the value of a parameter with the name
//   of one (a token to unsubscribe, the signature of a private file, the code a sign-in elsewhere comes back with). Of
//   the page's own, the path stays whole: its requests are found by it. Each upload carries that address too
//   (transport.js);
// - what follows the # in the page's address, where sites put tokens.
// The lists are agentcake/data/privacy.json's.

var META = 4 // protocol: rrweb EventType.Meta
var FULL_SNAPSHOT = 2 // protocol: rrweb EventType.FullSnapshot
var INCREMENTAL = 3 // protocol: rrweb EventType.IncrementalSnapshot
var MUTATION = 0 // protocol: rrweb IncrementalSource.Mutation
var INPUT = 5 // protocol: rrweb IncrementalSource.Input
var ADOPTED_STYLES = 15 // protocol: rrweb IncrementalSource.AdoptedStyleSheet
var TEXT = 3 // protocol: rrweb-snapshot NodeType.Text
var CDATA = 4 // protocol: rrweb-snapshot NodeType.CDATA
var COMMENT = 5 // protocol: rrweb-snapshot NodeType.Comment
var NOT_HELD = -1 // protocol: the id rrweb gives a node the replay does not hold
var MASK = '*' // protocol: what rrweb masks a character with

function named(list) {
  var names = Object.create(null) // with no name of its own: an attribute may be called constructor
  list.forEach(function (name) {
    names[name] = true
  })
  return names
}

var fields = named(CFG.privacy.field_tags)
var captions = named(CFG.privacy.caption_input_types)
var styles = named(CFG.privacy.style_tags)
var unseen = named(CFG.privacy.unseen_tags)
var looks = named(CFG.privacy.edited_kept_attributes)
var address = new RegExp(CFG.privacy.style_address, 'i')

var SOURCE = CFG.privacy.source
var shown = named(SOURCE.shown_attributes)
var metas = named(SOURCE.meta_kept)
var media = named(SOURCE.media_tags)
var links = named(SOURCE.link_tags)
var codeAttribute = pattern('code_attribute')
var codeAddress = pattern('code_address')
var fileAddress = pattern('file_address')
var shownFile = pattern('shown_file')
var pageLink = pattern('page_link')
var html = pattern('html')
var json = pattern('json')
var encodedJson = pattern('json_encoded')
var jsonNamespace = pattern('json_namespace')
var signedToken = pattern('token')
var tokenAttribute = pattern('token_attribute')
var tokenParameter = pattern('token_parameter')
// How any of these starts, in one look: a page has tens of thousands of attributes, and next to none is source.
var maybeSource = new RegExp(
  [codeAddress, fileAddress, json, encodedJson, jsonNamespace, signedToken]
    .map(function (each) {
      return each.source
    })
    .join('|'),
  'i'
)

function pattern(name) {
  return new RegExp(SOURCE[name].pattern, SOURCE[name].flags)
}

// What an attribute's name says of it, worked out once for each name. A page of XML has it as the page writes it.
var names = Object.create(null)

function about(written) {
  if (written in names) return names[written]
  var name = written.toLowerCase()
  names[written] = {
    name: name,
    isShown: name in shown,
    isCode: codeAttribute.test(name),
    isToken: tokenAttribute.test(name),
    isForScripts: name.indexOf('data-') === 0
  }
  return names[written]
}

// A property as the browser defines it: a form gives its field of that name instead (form.parentNode), and a document
// its form.
function reader(type, name) {
  var property = Object.getOwnPropertyDescriptor(type.prototype, name)
  if (property && property.get) return property.get
  return function () {
    return this[name]
  }
}

var typeOf = reader(Node, 'nodeType')
var parentNodeOf = reader(Node, 'parentNode')
var documentOf = reader(Node, 'ownerDocument')
var viewOf = reader(Document, 'defaultView')
var designModeOf = reader(Document, 'designMode')
var slotOfElement = reader(Element, 'assignedSlot')

function slotOf(node) {
  var type = typeOf.call(node)
  if (type === Node.ELEMENT_NODE) return slotOfElement.call(node)
  return type === Node.TEXT_NODE || type === Node.CDATA_SECTION_NODE ? node.assignedSlot : null
}

// A framework's sandbox may give a stand-in for the document as the parent of the page's root element (qiankun), which
// the browser refuses. Only then is the element asked for its document: that may be changed too (wujie).
function parentOf(node) {
  var parent = parentNodeOf.call(node)
  try {
    if (parent) typeOf.call(parent)
    return parent
  } catch (e) {
    return documentOf.call(node)
  }
}

// What is around a node where the page shows it: the slot its component shows it in, or its parent; around a shadow
// root its component, around a document the frame that shows it. null around the page itself, and undefined around what
// no page shows (any more).
function around(node) {
  var type = typeOf.call(node)
  if (type === Node.DOCUMENT_NODE) return viewOf.call(node) ? viewOf.call(node).frameElement : undefined
  if (type === Node.DOCUMENT_FRAGMENT_NODE) return node.host || undefined
  return slotOf(node) || parentOf(node) || undefined
}

// The element a node stands in, as the replay has it: its parent, a shadow root's component, or a document's frame.
function holderOf(node) {
  var parent = typeOf.call(node) === Node.DOCUMENT_NODE ? around(node) : parentOf(node)
  return parent && typeOf.call(parent) === Node.DOCUMENT_FRAGMENT_NODE ? around(parent) : parent || undefined
}

// Whether a node is a document all of which can be edited, an editor in a frame.
function inDesignMode(node) {
  return typeOf.call(node) === Node.DOCUMENT_NODE && designModeOf.call(node) === 'on'
}

/** Whether a node is an element the selector matches, or the page shows it inside one. Also yes when no page shows it,
 *  as no one can tell any more. known, a Map, keeps the answers while the page stands still. */
C.isInside = function (node, selector, known) {
  var passed = new Set() // a page may have changed what is around a node: never go in a circle
  var answer
  if (node && node.window === node) node = node.document // a window, the page's or a frame's that a sandbox listens on
  while (node && !passed.has(node)) {
    answer = known ? known.get(node) : undefined
    if (answer !== undefined) break
    passed.add(node)
    if (
      typeOf.call(node) === Node.ELEMENT_NODE
        ? Element.prototype.matches.call(node, selector)
        : selector === C.editableSelector && inDesignMode(node)
    ) {
      answer = true
      break
    }
    node = around(node)
  }
  if (answer === undefined) answer = node === undefined
  if (known) {
    passed.forEach(function (each) {
      known.set(each, answer)
    })
  }
  return answer
}

/** What the visitor may edit: text in there is what they typed, not the page's. An editable element says so itself; a
 *  document in design mode has no attribute: inDesignMode() tells, and :read-write tells rrweb. A browser that doesn't
 *  know :read-write goes without it: rrweb masks no text by a list it cannot read. */
C.editableSelector = (function () {
  var elements = CFG.privacy.mask_text_selector
  try {
    C.own(document, 'createDocumentFragment')().querySelector(CFG.privacy.editable_selector)
    return elements + ',' + CFG.privacy.editable_selector
  } catch (e) {
    return elements
  }
})()

function masked(text) {
  return MASK.repeat(text.length)
}

function maskedWords(text) {
  return text.replace(/\S/g, MASK)
}

// Whether an element's value is what someone put in: a field's, but not the words on a button, and a custom element's.
function takesValue(tag, live) {
  return tag in fields ? !(live && live.type in captions) : tag.indexOf('-') > 0
}

// Whether a text is JSON. It is read to tell it from a template ({name}) and from a script's own {a: 1}, but a long one
// isn't, as it may change with each key typed: no style goes by a text that long, whatever it is.
function isJson(text) {
  if (encodedJson.test(text)) return true
  text = text.replace(jsonNamespace, '')
  if (!json.test(text)) return false
  if (text.length > SOURCE.json_read_chars_max) return /[}\]]/.test(text.trim().slice(-1))
  try {
    return !!JSON.parse(text)
  } catch (e) {
    return false
  }
}

function maskedParameter(all, name, value) {
  return name + masked(value)
}

/** An address, or a part of one, without the secrets in it. The last one is remembered: each record asks for the
 * page's. */
C.withoutSecrets = (function () {
  var last, kept
  return function (address) {
    if (address !== last) kept = address.replace(tokenParameter, maskedParameter)
    last = address
    return kept
  }
})()

// Whether an attribute tells where someone goes from here, or what a frame shows: whoever has an address with a secret
// in it gets in there too. Of the links in the head, those to other pages do: a site may not give a style sheet without
// all that its address has.
function isWay(name, tag, live) {
  return tag in links || name === 'formaction' || (tag === 'link' && !!live && pageLink.test(live.rel))
}

// An attribute's text without what it holds for the page's scripts alone, and the address of a link, a form or a frame
// without the secrets in it. The attribute stays, and of an address the scheme: styles go by these.
function withoutSource(it, text, tag, live) {
  if (tag === 'meta' && it.name === 'content') return live && String(live.name).toLowerCase() in metas ? text : ''
  if (it.isShown) return text
  if (it.isCode && /\W/.test(text)) return ''
  if (it.isToken && text.length >= SOURCE.token_chars_min && !/\s/.test(text)) return ''
  if (maybeSource.test(text)) {
    if (codeAddress.test(text)) return 'javascript:'
    if (fileAddress.test(text)) {
      return !it.isForScripts && !(tag in links) && (tag in media || shownFile.test(text)) ? text : 'data:'
    }
    if (signedToken.test(text) || isJson(text)) return ''
  }
  if (text.indexOf('<') >= 0 && (it.isForScripts || /^\s*</.test(text)) && html.test(text)) return ''
  // Last: JSON with a part masked is no JSON any more, and the address of a file can be as long as the file.
  return isWay(it.name, tag, live) ? C.withoutSecrets(text) : text
}

// The attributes rrweb tells of an element, as the replay may hold them. `value`: what a field holds, where that is
// not the attribute's own text.
function cleanAttributes(attributes, tag, live, edited, value) {
  var takes = takesValue(tag, live)
  for (var written in attributes) {
    var it = about(written)
    var text = attributes[written]
    var isText = typeof text === 'string'
    if (takes && it.name === 'value') {
      if (isText) attributes[written] = masked(typeof value === 'string' ? value : text)
      continue
    }
    var isLost = it.name === 'srcdoc' || (it.name === 'selected' && tag === 'option') // the select's value tells it
    if (edited && !(tag in styles) && !isLost) {
      isLost = !(written in looks) || (it.name === 'style' && address.test(isText ? text : JSON.stringify(text)))
    }
    if (isLost) delete attributes[written]
    else if (isText && text) attributes[written] = withoutSource(it, text, tag, live)
  }
}

// A node shown inside a private element, as rrweb records one that is private itself: an empty box of its size.
function empty(node, live) {
  if (!node.attributes) {
    node.textContent = ''
    return
  }
  var box = Element.prototype.getBoundingClientRect.call(live)
  node.attributes = { class: node.attributes.class, rr_width: box.width + 'px', rr_height: box.height + 'px' }
  node.childNodes = []
}

// A CDATA section as the text that it is: in a page of XML, or in an SVG file that a script puts into any page. rrweb
// tells of one without its text, and its player can't make one in a page: the replay didn't open, or lacked the file. A
// style element's rules are told with the element.
function asText(node, live, parent) {
  node.type = TEXT
  node.textContent = live && !(parent.tagName in styles) ? live.data : ''
}

/** An event of rrweb's as the replay may hold it, or null when there is nothing left to tell. */
C.kept = function (event, mirror, blocked) {
  var data = event.data
  var known = { blocked: new Map(), editable: new Map() }
  var isPrivate = function (node) {
    return C.isInside(node, blocked, known.blocked)
  }
  var isEdited = function (node) {
    return C.isInside(node, C.editableSelector, known.editable)
  }
  // Whether the replay may tell of a node. Not of one that rrweb's mirror has forgotten (see holderOfAdded): no one can
  // ask where it stands, and the player doesn't find it either.
  var isShown = function (id) {
    var live = mirror.getNode(id)
    return !!live && !isPrivate(live)
  }
  // A node of rrweb's, with all it holds. parent: the one around it (its tag, and whether it is a component); edited:
  // whether it stands in what the visitor edits.
  var clean = function (node, parent, edited) {
    var live = mirror.getNode(node.id)
    if (node.type === CDATA) asText(node, live, parent)
    var slot = parent.isShadowHost && live ? slotOf(live) : null
    if (slot && isPrivate(slot)) return empty(node, live)
    edited = edited || (!!slot && isEdited(slot))
    if (node.attributes) {
      if ('rr_width' in node.attributes) return // private: rrweb has left its class and size
      // rrweb can't tell of a form with a field named matches or classList, and shows it.
      if (node.tagName === 'form' && live && isPrivate(live)) return empty(node, live)
      cleanAttributes(node.attributes, node.tagName, live, edited, node.tagName in fields && live ? live.value : null)
      edited = edited || ('contenteditable' in node.attributes && !/^false$/i.test(node.attributes.contenteditable))
    } else if (node.childNodes) {
      if (live && live !== document) C.frameAddress(C.own(live, 'URL'))
      edited = edited || (!!live && inDesignMode(live))
    } else if (node.type === COMMENT || parent.tagName === 'textarea' || parent.tagName in unseen) {
      node.textContent = '' // a textarea's is told only when it is empty now: what it held before
    } else if (edited && node.textContent && !(parent.tagName in styles)) {
      node.textContent = maskedWords(node.textContent)
    }
    if (!node.childNodes) return
    node.childNodes.forEach(function (child) {
      clean(child, node, edited)
    })
  }
  // The tag of a node the replay holds, and whether it is a component: what clean() asks of the node around.
  var held = function (node) {
    var meta = mirror.getMeta(node) || {}
    return { tagName: meta.tagName || '', isShadowHost: !!node.shadowRoot }
  }

  if (isPrivate(document)) return null // this page is in a private frame
  if (event.type === META) data.href = data.href.split('#')[0].replace(/\?[^]*/, C.withoutSecrets)
  if (event.type === FULL_SNAPSHOT) clean(data.node, {}, false)
  // A style sheet is kept whoever adopts it: rrweb sends its rules once, for all the components that share it.
  if (event.type !== INCREMENTAL || data.source === ADOPTED_STYLES) return event
  if (data.source !== MUTATION) {
    if (data.id !== undefined && !isShown(data.id)) return null
    if (data.source === INPUT && takesValue('input', mirror.getNode(data.id))) data.text = masked(data.text)
    return event
  }
  // The node itself tells where it was added, not parentId: rrweb's mirror forgets an element that the page moves into
  // a private one, or into or out of a component, yet rrweb goes on telling of what is added to it there.
  var holderOfAdded = function (add) {
    var live = mirror.getNode(add.node.id)
    return live ? holderOf(live) : undefined
  }
  data.adds = data.adds.filter(function (add) {
    return add.parentId !== NOT_HELD && !isPrivate(holderOfAdded(add))
  })
  data.adds.forEach(function (add) {
    var holder = holderOfAdded(add)
    clean(add.node, held(holder), isEdited(holder))
  })
  // Two ids and no more: told also where the mirror has forgotten the parent.
  data.removes = data.removes.filter(function (gone) {
    return gone.parentId !== NOT_HELD && !isPrivate(mirror.getNode(gone.parentId))
  })
  data.texts = data.texts.filter(function (change) {
    return isShown(change.id)
  })
  data.texts.forEach(function (change) {
    var live = mirror.getNode(change.id)
    var parent = live && around(live)
    if (!change.value || !parent) return
    var tag = held(parent).tagName
    if (tag in unseen || typeOf.call(live) === Node.COMMENT_NODE) change.value = ''
    else if (tag === 'textarea') change.value = masked(change.value)
    else if (!(tag in styles) && isEdited(parent)) change.value = maskedWords(change.value)
  })
  data.attributes = data.attributes.filter(function (change) {
    var live = mirror.getNode(change.id)
    if (!live || !isShown(change.id)) return false
    var parent = around(live)
    cleanAttributes(change.attributes, held(live).tagName, live, !!parent && isEdited(parent))
    return Object.keys(change.attributes).length > 0
  })
  return data.adds.length || data.removes.length || data.texts.length || data.attributes.length ? event : null
}

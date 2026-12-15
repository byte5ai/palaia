// palaia: export Apple Notes as files for import (format palaia-apple-notes, version 1).
// Run on the Mac: osascript -l JavaScript apple-notes-export.js apple-notes-export
// Reads every note through Notes' scripting interface; changes nothing in Notes.
// Writes into a new or empty folder only, and stops at the first file it cannot write.
ObjC.import('Foundation');

function run(argv) {
  var out = (argv && argv[0]) || 'apple-notes-export';
  var Notes = Application('Notes');
  var files = $.NSFileManager.defaultManager;

  function quoted(text) {
    return "'" + String(text).replace(/'/g, "'\\''") + "'";
  }
  // The command that exports again into a folder of its own.
  function retry() {
    var stamp = new Date().toISOString().replace(/[-:]/g, '').slice(0, 15);
    return 'osascript -l JavaScript apple-notes-export.js ' + quoted(out + '-' + stamp);
  }
  function fail(what, path) {
    throw new Error('Could not ' + what + ' ' + path + ': the export is incomplete. ' +
      'Make room on the disk or pick a folder you can write to, then run: ' + retry());
  }
  function mkdirs(path) {
    if (!files.createDirectoryAtPathWithIntermediateDirectoriesAttributesError($(path), true, $(), null)) {
      fail('create the folder', path);
    }
  }
  function write(path, text) {
    if (!$(text).writeToFileAtomicallyEncodingError($(path), true, $.NSUTF8StringEncoding, null)) {
      fail('write', path);
    }
  }

  // An earlier export in the same folder would leave notes renamed or
  // deleted since then beside the new ones: export into a new folder.
  var present = ObjC.unwrap(files.contentsOfDirectoryAtPathError($(out), null)) || [];
  if (present.length > 0) {
    throw new Error(out + ' is not empty: an earlier export there would mix old notes into ' +
      'this one. Export into a new folder: ' + retry());
  }
  function safe(name) {
    var text = String(name || '').replace(/[\/\\:*?"<>|\u0000-\u001f]/g, '-');
    text = text.replace(/^[.\s]+|[.\s]+$/g, '');
    return text.slice(0, 60) || 'Untitled';
  }
  function iso(date) {
    return date ? date.toISOString() : null;
  }
  // The folder names from the account down to the note's folder.
  function folderPath(container) {
    var names = [];
    var current = container;
    for (var guard = 0; current && guard < 32; guard++) {
      try { names.unshift(current.name()); } catch (e) { break; }
      try { current = current.container(); } catch (e) { current = null; }
    }
    return names;
  }

  var ids = Notes.notes.id();
  var count = { notes: 0, locked: 0, images: 0 };
  for (var i = 0; i < ids.length; i++) {
    var note = Notes.notes.byId(ids[i]);
    var key = safe(String(ids[i]).split('/').pop());
    var path = folderPath(note.container());
    var record = {
      format: 'palaia-apple-notes',
      version: 1,
      id: ids[i],
      title: note.name(),
      account: path.length ? path[0] : '',
      folder: path.slice(1),
      created: iso(note.creationDate()),
      modified: iso(note.modificationDate()),
      locked: note.passwordProtected(),
    };
    try { record.shared = note.shared(); } catch (e) { /* older Notes */ }
    if (record.locked) {
      count.locked++;
    } else {
      var images = 0;
      // Pictures sit in the body as data: URLs; save each as a file.
      record.html = note.body().replace(
        /(<img\b[^>]*?\bsrc=")data:([\w.+-]+\/[\w.+-]+);base64,([^"]*)"/g,
        function (match, head, type, data) {
          images++;
          var ext = (type.split('/')[1] || 'bin').replace(/[^A-Za-z0-9]/g, '');
          var folder = 'attachments/' + key;
          var file = folder + '/image-' + images + '.' + ext;
          mkdirs(out + '/' + folder);
          var bytes = $.NSData.alloc
            .initWithBase64EncodedStringOptions($(data), $.NSDataBase64DecodingIgnoreUnknownCharacters);
          if (!bytes || !bytes.writeToFileAtomically($(out + '/' + file), true)) {
            fail('write the picture', out + '/' + file);
          }
          return head + file + '"';
        }
      );
      count.images += images;
      record.attachments = [];
      try {
        record.attachments = note.attachments().map(function (a) { return { name: a.name() }; });
      } catch (e) { /* no attachments */ }
    }
    var dir = out + '/notes/' + path.map(safe).join('/');
    mkdirs(dir);
    write(dir + '/' + safe(record.title) + ' ' + key + '.json', JSON.stringify(record, null, 2));
    count.notes++;
  }
  mkdirs(out);
  write(out + '/palaia-apple-notes.json', JSON.stringify({
    format: 'palaia-apple-notes',
    version: 1,
    exported: new Date().toISOString(),
    notes: count.notes,
    locked: count.locked,
    images: count.images,
  }, null, 2));
  return 'Exported ' + count.notes + ' notes (' + count.locked + ' locked, left out) and ' +
    count.images + ' pictures to ' + out;
}

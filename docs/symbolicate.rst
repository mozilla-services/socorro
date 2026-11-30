.. _symbolicate-chapter:

symbolicate-stacks
==================

Socorro uses ``symbolicate-stacks`` from
`<https://github.com/mozilla/symbolicate-stacks>`__ to symbolicate the stacks in
the ``StackTraces`` crash annotation.

Unlike ``minidump-stackwalk`` (see :ref:`stackwalk-chapter`), it doesn't walk
the stack. The crash reporter client walks the stack and puts the unsymbolicated
stacks in the ``StackTraces`` crash annotation, and ``symbolicate-stacks``
symbolicates them.

Currently, Socorro only uses ``symbolicate-stacks`` for crash pings. Crash
reports are still walked and symbolicated by ``minidump-stackwalk``.


releases
--------

``symbolicate-stacks`` is built and released in the same tarball as
``minidump-stackwalk`` by
`<https://github.com/mozilla-services/socorro-stackwalk>`__. Each binary is
pinned to its own version and has its own ``<binary>.version.json`` file.

There are instructions in the ``README.md`` for maintaining it.

The binary is added to the Docker image in ``/stackwalk-rust/`` alongside
``minidump-stackwalk`` by ``docker/set_up_stackwalker.sh``.


how the processor runs it
-------------------------

The ``SymbolicateRule`` processor rule runs ``symbolicate-stacks`` as a
subprocess for crash pings that have a ``StackTraces`` crash annotation. It:

1. writes the raw crash (which includes ``StackTraces``) to a file and passes it
   with ``--input-file``
2. passes the symbols servers and cache directory as extra arguments, each one
   line of TOML
3. reads the output from the file passed with ``--output-file``

``symbolicate-stacks`` outputs the crash data structure that signature
generation takes as input (see ``socorro/signature/schema.rst``).
``SymbolicateRule`` converts that into the ``json_dump`` structure, so
signature generation and the other processor rules work the same way for crash
pings as for crash reports. ``json_dump`` for a crash ping only has the parts
that ``symbolicate-stacks`` provides:

* ``crash_info.type`` and ``crash_info.crashing_thread``
* ``threads`` (the crash reporter only includes the crashing thread for most
  crashes)
* ``system_info.os``

The rule also sets the ``symbolicate_exit_code``, ``symbolicate_status_string``,
``symbolicate_success``, ``symbolicate_stderr``, and ``symbolicate_version``
fields in the processed crash, and emits the ``processor.symbolicate.run``
metric.


symbols and cache
-----------------

``symbolicate-stacks`` uses the same symbols servers as ``minidump-stackwalk``
(``STACKWALKER_SYMBOLS_URLS``).

It caches downloaded symbols files in a ``symbolicate-stacks`` subdirectory of
``SYMBOLS_CACHE_PATH``. ``minidump-stackwalk`` and ``symbolicate-stacks`` use
different file names for cached symbols, so they can't reuse each other's
files. The cache manager limits the total size of both to
``SYMBOLS_CACHE_MAX_SIZE``.


configuration
-------------

See ``SYMBOLICATOR_COMMAND_PATH`` and ``SYMBOLICATOR_KILL_TIMEOUT`` in
:ref:`configuration-chapter`.


debugging
---------

The ``socorro-stackwalk`` repository has a ``bin/run_symbolicate.sh`` script for
running ``symbolicate-stacks`` on a crash like the processor does.

``symbolicate-stacks`` logs to stderr. The last 10 lines are saved in the
protected ``symbolicate_stderr`` field of the processed crash.

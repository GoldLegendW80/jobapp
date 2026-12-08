#!/usr/bin/env perl
# watchdog.pl <seconds> <command ...>: the time limit of the gh and git calls of ops/ship.sh and
# ops/deploy-checked.sh. On the deadline the command gets TERM, KILL 2 s later, and this exits 142;
# INT, TERM and HUP are passed on to it; otherwise its status (128+n for signal n). A child, not an
# alarm before exec: gh is a Go binary, which ignores SIGALRM.
use strict;
use warnings;
use POSIX qw(WNOHANG _exit);

my $TIMED_OUT = 142;
my $GRACE_TENTHS = 20;
my $seconds = shift @ARGV;
die "usage: watchdog.pl <seconds> <command ...>\n"
  unless defined $seconds && $seconds =~ /^[1-9][0-9]*$/ && @ARGV;

my ($pid, @early);
my @PASSED = qw(INT TERM HUP);
$SIG{$_} = sub { $pid ? kill($_[0], $pid) : push(@early, $_[0]) } for @PASSED;
$pid = fork() // die "watchdog.pl: fork: $!\n";
if (!$pid) {
  $SIG{$_} = 'DEFAULT' for @PASSED;
  exec { $ARGV[0] } @ARGV or do { print STDERR "watchdog.pl: $ARGV[0]: $!\n"; _exit(127) };
}
kill $_, $pid for @early;
$SIG{ALRM} = sub {
  kill 'TERM', $pid;
  for (1 .. $GRACE_TENTHS) {
    exit $TIMED_OUT if waitpid($pid, WNOHANG) == $pid;
    select undef, undef, undef, 0.1;
  }
  kill 'KILL', $pid;
  waitpid $pid, 0;
  exit $TIMED_OUT;
};
alarm $seconds;
waitpid $pid, 0;
exit($? & 127 ? 128 + ($? & 127) : $? >> 8);

set pagination off
set debuginfod enabled off
handle SIGSEGV nostop noprint pass
set $n = 0
break *(f_rec__rec_bytes_address_1616+394)
commands
silent
printf "address %#lx\n", $rcx
info symbol $rcx
bt 4
set $n = $n + 1
if $n > 25
kill
quit
end
continue
end
run

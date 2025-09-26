// mis_app/static/js/toast-notifications.js

const Toast = Swal.mixin({
    toast: true,
    position: 'top-end',
    showConfirmButton: false,
    timer: 3000,
    timerProgressBar: true,
    didOpen: (toast) => {
        toast.addEventListener('mouseenter', Swal.stopTimer);
        toast.addEventListener('mouseleave', Swal.resumeTimer);
    }
});

function showSuccess(message) {
    Toast.fire({
        icon: 'success',
        title: message
    });
}

function showError(message) {
    Toast.fire({
        icon: 'error',
        title: message
    });
}

function showWarning(message) {
    Toast.fire({
        icon: 'warning',
        title: message
    });
}

function showInfo(message) {
    Toast.fire({
        icon: 'info',
        title: message
    });
}